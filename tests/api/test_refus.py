"""Le format des refus : {erreur, champs, detail}, la phrase de chaque règle sous son champ, jamais « Valeurs
invalides »."""

from pydantic import BaseModel, Field, ValidationError

from api.services import refus

FINE = " "


def _sans_fines(texte: str) -> str:
    return texte.replace(FINE, " ")


class _Meshy(BaseModel):
    credits: int = Field(1000, ge=0, le=1_000_000)


class _Corps(BaseModel):
    meshy: _Meshy = _Meshy()
    nom: str | None = Field(None, min_length=1, max_length=120)
    palette: dict[str, str] = Field(
        {f"c{i}": "#000000" for i in range(8)},
        min_length=8,
        max_length=12,
        json_schema_extra=refus.phrases(
            too_short="La palette compte {min_length} couleurs au moins ({actual_length} aujourd'hui)"
        ),
    )
    densite: float | None = Field(None, gt=0)
    relances: int = Field(3, ge=0, le=5)


def _champs(**corps) -> dict[str, str]:
    try:
        _Corps.model_validate(corps)
    except ValidationError as e:
        erreurs = [{**x, "loc": ("body", *x["loc"])} for x in e.errors()]
        return {k: _sans_fines(v) for k, v in refus.champs_des_erreurs(erreurs, _Corps).items()}
    return {}


def test_chaque_regle_se_dit_avec_sa_valeur_limite():
    assert _champs(nom="x" * 121) == {"nom": "120 caractères au plus"}
    assert _champs(nom="") == {"nom": "Ce champ ne peut pas rester vide"}
    # Les deux bornes d'un nombre, même quand une seule manque.
    assert _champs(meshy={"credits": -1}) == {"meshy.credits": "Un nombre entre 0 et 1 000 000"}
    assert _champs(meshy={"credits": 2_000_000}) == {
        "meshy.credits": "Un nombre entre 0 et 1 000 000"
    }
    assert _champs(relances=9) == {"relances": "Un nombre entre 0 et 5"}
    assert _champs(densite=0) == {"densite": "Un nombre au-dessus de 0"}
    # Ce qui n'est pas un nombre, ou pas un nombre entier.
    assert _champs(meshy={"credits": "beaucoup"}) == {"meshy.credits": "Indique un nombre"}
    assert _champs(relances=1.5) == {"relances": "Indique un nombre entier"}
    # La phrase propre à un champ, avec les valeurs de sa règle.
    assert _champs(palette={"a": "#000000"}) == {
        "palette": "La palette compte 8 couleurs au moins (1 aujourd'hui)"
    }
    assert _champs(palette={f"c{i}": "#000000" for i in range(13)}) == {
        "palette": "12 au plus (13 aujourd'hui)"
    }


def test_un_nombre_s_ecrit_comme_a_l_ecran():
    assert refus.nombre(1_000_000) == f"1{FINE}000{FINE}000"
    assert refus.nombre(10_000.0) == f"10{FINE}000" and refus.nombre(0.5) == "0,5"
    assert refus.phrase_des_bornes({"ge": 1, "le": 8}) == "Un nombre entre 1 et 8"
    assert refus.phrase_des_bornes({"le": 5}) == "Un nombre de 5 au plus"
    assert refus.phrase_des_bornes({"ge": 3}) == "Un nombre de 3 ou plus"


def test_un_refus_de_l_api_porte_erreur_et_champs_jamais_valeurs_invalides(client):
    corps = client.get("/api/reglages").json()
    corps["services"]["meshy"]["credits_mensuels"] = -1
    r = client.put("/api/reglages", json=corps)
    assert r.status_code == 422
    j = r.json()
    assert set(j) == {"erreur", "champs", "detail"} and j["detail"] is None
    assert {k: _sans_fines(v) for k, v in j["champs"].items()} == {
        "services.meshy.credits_mensuels": "Un nombre entre 0 et 1 000 000"
    }
    assert j["erreur"] and "Valeurs invalides" not in r.text
    # Plusieurs champs : chacun sa phrase, et une phrase qui les compte.
    corps["files"]["relances_max"] = 9
    j = client.put("/api/reglages", json=corps).json()
    assert set(j["champs"]) == {"services.meshy.credits_mensuels", "files.relances_max"}
    assert j["erreur"] == "2 valeurs ne suivent pas leur règle : chacune la dit sous son champ"
    # Un paramètre d'adresse aussi.
    r = client.get("/api/lots/abc")
    assert r.status_code == 422 and r.json()["champs"] == {"lot_id": "Indique un nombre"}


def test_un_service_refuse_une_valeur_sous_son_champ():
    e = refus.Refus(
        {"nom": "Ce nom est déjà pris"}, "Ce nom est déjà pris : choisis-en un autre", 409
    )
    assert (str(e), e.champs, e.code) == (
        "Ce nom est déjà pris : choisis-en un autre",
        {"nom": "Ce nom est déjà pris"},
        409,
    )
    # Sans phrase d'ensemble : celle du champ.
    assert str(refus.Refus({"nom": "Donne un nom au projet"})) == "Donne un nom au projet"
