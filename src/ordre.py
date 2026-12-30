"""
ordre.py : tour de role entre les cases choisies par le joueur (modules Materiaux et Recrutement).

30/12 : la case qui attend depuis le plus longtemps passe la premiere, et cet ordre est garde apres un arret ou une coupure. Avant :
  - chaque relance repartait de la 1re case : les dernieres n'etaient presque jamais lancees si le bot redemarrait souvent ;
  - une case sautee (pas assez de ressources) perdait son tour, au lieu de passer des que ses ressources sont la.
L'ordre est garde avec le nom des cases, pas leur place : il reste juste si le joueur change sa liste entre deux lancements.
"""


class Ordre:
    def __init__(self, garde=None):
        """garde : ce que rend `files` (lu dans un fichier) ; illisible = ordre du joueur."""
        self.files = {}                         # cle du batiment -> noms des cases, celle qui attend depuis le plus longtemps d'abord
        for cle, noms in (garde.items() if isinstance(garde, dict) else ()):
            if isinstance(noms, list) and all(isinstance(n, str) for n in noms):
                self.files[cle] = list(noms)

    def copie(self):
        return Ordre(self.files)

    def rangs(self, cle, noms):
        """Rangs des cases (noms, dans l'ordre du joueur), dans l'ordre ou il faut les essayer. Une case nouvelle passe d'abord."""
        libres = {}
        for i, n in enumerate(noms):
            libres.setdefault(n, []).append(i)
        connus = [libres[n].pop(0) for n in self.files.get(cle, ()) if libres.get(n)]
        return [i for i in range(len(noms)) if i not in connus] + connus

    def lancee(self, cle, noms, rang):
        """Cette case vient d'etre lancee : elle passe derriere les autres."""
        self.files[cle] = [noms[i] for i in self.rangs(cle, noms) if i != rang] + [noms[rang]]
