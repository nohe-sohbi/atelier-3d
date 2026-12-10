// Atelier 3D : pose la collision des objets du pack quand Unity les importe.
//
// Chaque .fbx du pack porte ses niveaux de détail « <nom>_LOD0 » à « <nom>_LOD2 » (Unity en fait seul un LOD Group)
// et sa collision « <nom>_COL ». Ce script, rangé dans un dossier « Editor », donne à « <nom>_COL » un MeshCollider
// avec son maillage, puis retire son rendu : la collision ne se voit pas dans le jeu.
using UnityEditor;
using UnityEngine;

public class AtelierCollisions : AssetPostprocessor
{
    void OnPostprocessModel(GameObject racine)
    {
        foreach (MeshFilter filtre in racine.GetComponentsInChildren<MeshFilter>(true))
        {
            if (!filtre.name.EndsWith("_COL"))
            {
                continue;
            }
            GameObject collision = filtre.gameObject;
            MeshCollider collider = collision.AddComponent<MeshCollider>();
            collider.sharedMesh = filtre.sharedMesh;
            collider.convex = true;
            MeshRenderer rendu = collision.GetComponent<MeshRenderer>();
            if (rendu != null)
            {
                Object.DestroyImmediate(rendu);
            }
            Object.DestroyImmediate(filtre);
        }
    }
}
