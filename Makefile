# Commandes du projet (Linux et macOS). Python : celui de .venv s'il existe.
PY ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)
PHRASES ?=

.PHONY: scenarios memoire test e2e

# Les scénarios : la preuve de ce que fait l'app. Toutes les phrases, ou quelques-unes : PHRASES="C-01 V-02".
scenarios:
	$(PY) -m tests.acceptance.acceptance_lanceur $(PHRASES)

# La mémoire du projet (PRODUIT.md, ARCHITECTURE.md) dit-elle vrai ?
memoire:
	$(PY) scripts/memoire.py

# La suite complète, sans Blender ni navigateur.
test:
	$(PY) -m ruff check api tests worker pipeline generators scripts
	$(PY) -m pytest -q
	npm --prefix web test
	$(MAKE) scenarios
	$(MAKE) memoire

# Bout en bout dans un vrai navigateur (Chromium de Playwright).
e2e:
	npm --prefix web run test:e2e
