/** Une demande d'accès d'un appareil du réseau (« Un appareil demande l'accès : 192.168.1.42 · Safari sur
 *  iPhone »), un bandeau d'id `demande_acces_<n>` : l'en-tête la montre sur chaque page de l'ordinateur, l'accueil ne
 *  la répète pas. */
export function estDemandeDAcces(b: { id: string }): boolean {
  return b.id.startsWith("demande_acces_");
}
