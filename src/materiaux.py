#!/usr/bin/env python3
"""
materiaux.py : module MATERIAUX - fabrique les materiaux des engins speciaux.

3 parties (demande du 13/11), chacune avec 6 emplacements (2 gratuits, 4 payants) :
  - raffinerie : bois raffine, pierre raffinee (a partir du bois et de la pierre) ;
  - outilleur : 8 composants (vis, poudre noire, scie, perceuse, pied-de-biche, lanieres de cuir, chaines, plaques) a partir du
    bois/de la pierre raffines et des ressources des royaumes ;
  - butin du dragon : tuiles d'ecailles de dragon, amulettes metamorphes.
Pour chaque partie, le joueur remplit 6 cases (materiau + manuel court 1 h ou long 5 h) ; le bot lance ces fabrications a tour
de role dans les emplacements libres, au plus haut niveau de manuel debloque.
23/12 : les ressources sont verifiees AVANT chaque lancement, rien n'est essaye (aucune demande refusee). Une case sans assez de
ressources est sautee, les autres continuent. Si AUCUNE case n'a ses ressources, le bot choisit un autre materiau du meme batiment
(raffinerie, outilleur) dont toutes les ressources sont la : celui dont le compte a le moins, avec le manuel des cases ; sauf si
ce qui manque est en chemin (module transferts) et arrive avant que le batiment n'ait plus rien a faire : la place attend.
30/12 : la case qui attend depuis le plus longtemps passe la premiere, et cet ordre est garde apres un arret (ordre.py).
Le module annonce aussi au module transferts ce que ses cases vont depenser (besoins).

Messages du jeu (captures du 08/11 et 13/11) :
  crin {} -> {"CAI": [{"CBI": [{"KID","AID","OID": batiment,"CQID": 1 raffinerie / 2 outilleur / 3 butin du dragon,
              "PS": {"CRID": [en fabrication], "RUT": [secondes restantes de l'emplacement payant]},
              "QS": {"CRID": [en attente], "RUT": [3 emplacements payants]}}],
              "CE": [[616, [recettes debloquees], ...], ...]}]}
  crst {"KID","AID","OID","PWR":0,"CRID": recette} -> meme bloc que crin pour ce batiment ; code 63 = file pleine
  crun {"KID","AID","OID","S":[n],"ST":"production"|"queue"} : achat de l'emplacement payant n (production : 1 ; attente : 1 a 3),
       7 jours (capture du 13/11) -> meme bloc ; un emplacement expire disparait de la liste RUT
  sce -> [["RL", 7070], ["CO3", 6155]] : stocks (bois raffine, composants, tuiles...) apres chaque changement (Jeu.monnaie)
  grc -> {"AID": chateau, "W": bois, "S": pierre, "C","O","G","I"...} : ressources du chateau apres chaque depense ; sce et grc
         arrivent AVANT la reponse crst. Cout reel = cout de base de la recette (captures : aucune reduction)
  "S" (bloc crin) : etat du batiment ; en construction ou en demolition, le jeu ne permet ni fabrication ni achat
items.json : craftingRecipes (groupe, niveau, Short/Long, couts), craftingQueues (prix des emplacements payants)
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tours   # noqa: E402
from ordre import Ordre  # noqa: E402
from tours import ArretModule, duree  # noqa: E402

T = tours.T
RUBRIQUE = "materiaux"
FICHIER_ETAT = os.path.join(tours.DOSSIER_CAPTURES, "etat_materiaux.json")     # ordre d'attente des cases (ordre.py)
PARTIES = {"raffinerie": 1, "outilleur": 2, "dragon": 3}           # partie -> craftingQueueId
NOMS_PARTIES = {"raffinerie": "raffinerie", "outilleur": "outilleur", "dragon": "butin du dragon"}
CASES = 6
MANUELS = {"court": "Short", "long": "Long"}
# groupe de recettes -> (partie, cle du stock produit, nom)
MATERIAUX = {1: ("raffinerie", "RL", "Bois raffine"), 2: ("raffinerie", "RS", "Pierre raffinee"),
             3: ("outilleur", "CO1", "Vis"), 4: ("outilleur", "CO2", "Poudre noire"), 5: ("outilleur", "CO3", "Scie"),
             6: ("outilleur", "CO4", "Perceuse"), 7: ("outilleur", "CO5", "Pied-de-biche"),
             8: ("outilleur", "CO6", "Lanieres de cuir"), 9: ("outilleur", "CO7", "Chaines"),
             10: ("outilleur", "CO8", "Plaques de metal"),
             11: ("dragon", "DST", "Tuiles d'ecailles de dragon"), 12: ("dragon", "DC", "Amulettes metamorphes")}
# cout dans items.json -> cle du stock (ressources du chateau, monnaies du compte)
COUTS = {"costWood": "W", "costStone": "S", "costCoal": "C", "costOil": "O", "costGlass": "G", "costIron": "I",
         "costRefinedLumber": "RL", "costRefinedStone": "RS", "costLegendaryToken": "LT", "costLegendaryMaterial": "LM",
         "costSceatToken": "STP", "costC1": "C1", "costSteel": "STEEL", "costDragonGlass": "DG", "costDragonCharm": "DC",
         "costDragonScaleSplinters": "DSS"}
NOMS_STOCK = {"W": "bois", "S": "pierre", "C": "charbon", "O": "huile", "G": "verre", "I": "fer", "RL": "bois raffine",
              "RS": "pierre raffinee", "LT": "jetons legendaires", "LM": "materiaux legendaires", "STP": "jetons",
              "C1": "pieces"}
RESSOURCES_CHATEAU = ("W", "S", "C", "O", "G", "I")
EFFET_RECETTES = 616            # enableCraftingRecipes
CODE_PLEIN = 63
PAS_FONCTIONNEL = (0, 1, 2, 5, 6)       # etats d'un batiment en construction ou en demolition (IsoBuildingStateEnum)
# materiaux choisis par le bot quand les cases du joueur n'ont pas leurs ressources (23/12) ; pas le butin du dragon : il se paie en
# jetons et materiaux legendaires, que le joueur garde peut-etre pour autre chose
AUTOMATIQUES = ("raffinerie", "outilleur")
PAUSE = 300
ATTENTE_ENVOI = 300                     # un envoi est attendu s'il arrive au moins 5 min avant la fin des fabrications
PAUSE_REFUS = 3600                      # refus du jeu malgre les verifications (ne devrait pas arriver)


def nom_mat(g):
    return MATERIAUX.get(g, (None, None, "materiau %s" % g))[2]


def charger_recettes(fichier=None):
    """items.json -> ({recette: {"groupe","niveau","type","file","duree","couts": {cle: q},"gain"}}, prix des emplacements)."""
    with open(fichier or tours.FICHIER_ITEMS, encoding="utf-8") as f:
        d = json.load(f)
    gains = {}
    for r in d.get("rewards") or []:
        for k, v in r.items():
            if k.startswith("add"):
                try:
                    gains[str(r["rewardID"])] = int(v)
                except (TypeError, ValueError):
                    pass
    recettes = {}
    for r in d["craftingRecipes"]:
        try:
            g = int(r["recipeGroupID"])
            if g not in MATERIAUX or r.get("type") not in MANUELS.values():
                continue
            couts = {COUTS[k]: int(v) for k, v in r.items() if k in COUTS and int(v) > 0}
            if any(k.startswith("cost") and k not in COUTS and k != "costC2" for k in r) or r.get("costC2"):
                continue                                    # cout inconnu ou en rubis : jamais
            recettes[int(r["craftingRecipeId"])] = {
                "groupe": g, "niveau": int(r["level"]), "type": r["type"], "file": int(r["queueTypeId"]),
                "duree": int(r.get("craftingDuration") or 0), "couts": couts,
                "gain": gains.get(str(r.get("rewardIDs", "")).split(",")[0], 0)}
        except (KeyError, TypeError, ValueError):
            continue
    prix = {}
    for q in d.get("craftingQueues") or []:
        try:
            prix[int(q["craftingQueueId"])] = {"production": int(q["productionSlotUnlockCostC1"]),
                                               "attente": [int(x) for x in str(q["queueSlotUnlockCostC1"]).split(",")]}
        except (KeyError, TypeError, ValueError):
            continue
    return recettes, prix


def lire_debloquees(cai):
    """Bloc CAI (crin) -> set des recettes debloquees (effet 616)."""
    res = set()
    for bloc in cai if isinstance(cai, list) else []:
        for e in (bloc or {}).get("CE") or [] if isinstance(bloc, dict) else []:
            if isinstance(e, list) and len(e) >= 2 and e[0] == EFFET_RECETTES and isinstance(e[1], list):
                res.update(x for x in e[1] if isinstance(x, int))
    return res


PAYANTS_PRODUCTION, PAYANTS_ATTENTE = 1, 3


def lire_file(cbi):
    """Bloc d'un batiment -> {"places","occupees","libres","production","attente","payants_actifs","payants"} ; None si illisible.
    production / attente = emplacements payants actifs (un emplacement expire disparait de RUT)."""
    if not isinstance(cbi, dict) or not isinstance(cbi.get("PS"), dict) or not isinstance(cbi.get("QS"), dict):
        return None
    ps, qs = cbi["PS"], cbi["QS"]
    prod = sum(1 for x in ps.get("RUT") or [] if isinstance(x, (int, float)) and x > 0)
    att = sum(1 for x in qs.get("RUT") or [] if isinstance(x, (int, float)) and x > 0)
    places = 2 + prod + att
    occupees = len(ps.get("CRID") or []) + len(qs.get("CRID") or [])
    return {"places": places, "occupees": occupees, "libres": max(0, places - occupees), "production": prod, "attente": att,
            "payants_actifs": prod + att, "payants": PAYANTS_PRODUCTION + PAYANTS_ATTENTE}


def lignes(cbi, recettes):
    """Bloc d'un batiment -> secondes avant que chaque ligne de production n'ait plus rien a faire, file d'attente comprise."""
    def duree_de(crid):
        return (recettes.get(crid) or {}).get("duree") or 3600
    ps, qs = cbi["PS"], cbi["QS"]
    reste = [x if isinstance(x, (int, float)) and x >= 0 else None for x in ps.get("RCT") or []]
    fins = [reste[i] if i < len(reste) and reste[i] is not None else duree_de(c) for i, c in enumerate(ps.get("CRID") or [])]
    fins += [0] * (1 + lire_file(cbi)["production"] - len(fins))
    for c in qs.get("CRID") or []:
        fins.sort()
        fins[0] += duree_de(c)
    return sorted(fins)


def config_valide(cfg):
    try:
        un = False
        for p in PARTIES:
            bloc = cfg.get(p) or {}
            cases = bloc.get("cases", [])
            if not isinstance(cases, list) or len(cases) > CASES or not isinstance(bloc.get("acheter", False), bool):
                return False
            for c in cases:
                if c is None:
                    continue
                if not isinstance(c, dict) or c.get("manuel") not in MANUELS or MATERIAUX.get(c.get("groupe"), (None,))[0] != p:
                    return False
                un = True
        return un
    except AttributeError:
        return False


def resume_config(cfg):
    lignes = []
    for p in PARTIES:
        bloc = cfg.get(p) or {}
        cases = [c for c in bloc.get("cases") or [] if c]
        if cases:
            lignes.append("%s : %s%s" % (NOMS_PARTIES[p], ", ".join("%s (%s)" % (nom_mat(c["groupe"]), c["manuel"]) for c in cases),
                                         " ; emplacements payants achetes automatiquement (s'ils manquent ou ont expire)" if bloc.get("acheter") else ""))
    lignes.append("plus haut manuel debloque ; ressources verifiees avant chaque fabrication")
    autos = [NOMS_PARTIES[p] for p in AUTOMATIQUES if any((cfg.get(p) or {}).get("cases") or [])]
    if autos:
        lignes.append("%s : si aucune case n'a ses ressources, le bot choisit un autre materiau possible" % " et ".join(autos))
    return lignes


def noms_cases(cases):
    return ["%d:%s" % (c["groupe"], c["manuel"]) for c in cases]


def lire_ordre(fichier):
    try:
        with open(fichier, encoding="utf-8") as f:
            return Ordre(json.load(f).get("ordre"))
    except (OSError, ValueError, AttributeError, TypeError):
        return Ordre()


class ModuleMateriaux:
    DUREE_ETAPE = 6              # 27/12 : s (un batiment) ; pas commence si une forteresse s'ouvre avant (Partage.depart_bientot)
    NOM_MODULE = "MATERIAUX"

    def __init__(self, jeu, cfg, recettes, prix=None, partage=None, sortie=print, horloge=time.time, simulation=False,
                 fichier=None):
        self.jeu, self.cfg, self.recettes, self.prix = jeu, cfg, recettes, prix or {}
        self.sortie, self.horloge, self.simulation = sortie, horloge, simulation
        self.partage = partage or tours.Partage()
        self.ressources = {}                    # chateau -> ressources (dcl a chaque passage, puis grc)
        self.simules = {}                       # simulation : ce qui aurait ete depense a ce passage
        self.faits = []
        self.debloquees = set()
        self.fichier = fichier                  # FICHIER_ETAT, ou None (simulation, essais) : rien n'est garde
        self.ordre = lire_ordre(fichier)        # partie -> ordre d'attente des cases
        self.bloquees = {}                      # recette refusee par le jeu -> pas de nouvel essai avant
        self.refus = {}                         # partie ou le jeu refuse plusieurs recettes -> pas de nouvel essai avant
        self.achat_refuse = {}                  # partie -> pas de nouvel achat avant
        self.dits = {}
        self.nb_attaques = 0
        self.nb_fabrications = 0
        if isinstance(getattr(jeu, "ecouteurs", None), list):
            jeu.ecouteurs.append(self._ecouter)
        self.partage.besoins[self.NOM_MODULE] = self.besoins

    # ------------------------------------------------------------------ outils
    def _dire_une_fois(self, cle, texte, sujet=None):
        """sujet : ce qui doit changer pour que la ligne soit reecrite (defaut : le texte lui-meme)."""
        if self.dits.get(cle) != (sujet or texte):
            self.dits[cle] = sujet or texte
            self.sortie(texte)

    def _ecouter(self, msg):
        """Ressources du chateau, envoyees par le jeu apres chaque depense (grc). Les monnaies du compte : Jeu.monnaie."""
        try:
            if msg[0] != "grc" or msg[1] != 0:
                return
        except (TypeError, IndexError):
            return
        d = T.json_ou_none(msg[2])
        if isinstance(d, dict) and d.get("AID") in self.ressources:
            vues = {r: int(d[r]) for r in RESSOURCES_CHATEAU if isinstance(d.get(r), (int, float)) and not isinstance(d.get(r), bool)}
            self.ressources[d["AID"]].update(vues)

    async def _demander(self, cmd, donnees, attendu=None, delai=10):
        await self.jeu.vider()
        await self.jeu.envoyer(cmd, donnees)
        return await self.jeu.attendre(attendu or cmd, delai)

    def recette(self, groupe, manuel):
        """Plus haut niveau debloque pour ce materiau et ce manuel (None si aucun)."""
        typ = MANUELS[manuel]
        ok = [(r["niveau"], rid) for rid, r in self.recettes.items()
              if r["groupe"] == groupe and r["type"] == typ and rid in self.debloquees]
        return max(ok)[1] if ok else None

    # ------------------------------------------------------------------ verifications (23/12 : tout est verifie AVANT de lancer)
    def _stock(self, cle, aid):
        """Stock du moment ; None = pas donne par le jeu. En simulation : moins ce qui aurait deja ete depense."""
        if cle in RESSOURCES_CHATEAU:
            v = (self.ressources.get(aid) or {}).get(cle)
        else:
            v = self.jeu.monnaie(cle)
            if v is None and cle == "C1":
                v = self.partage.pieces
        return None if v is None else v - self.simules.get((aid, cle), 0)

    def _depenser(self, couts, aid, avant):
        """Apres un lancement accepte : le jeu a normalement deja envoye les nouveaux stocks ; sinon ils sont calcules ici."""
        for k, q in couts.items():
            if self.simulation:
                self.simules[(aid, k)] = self.simules.get((aid, k), 0) + q
            elif self._stock(k, aid) == avant.get(k) and avant.get(k) is not None:
                if k in RESSOURCES_CHATEAU:
                    self.ressources[aid][k] -= q
                elif k in self.jeu.monnaies:
                    self.jeu.monnaies[k] = max(0, self.jeu.monnaies[k] - q)

    def manque(self, rid, aid):
        """{ressource: (stock ou None, il en faut)} : ce qui manque pour la recette ; vide = tout y est."""
        res = {}
        for k, q in self.recettes[rid]["couts"].items():
            dispo = self._stock(k, aid)
            if dispo is None or dispo < q:
                res[k] = (dispo, q)
        return res

    def _bloquee(self, rid):
        return self.bloquees.get(rid, 0) > self.horloge()

    def _choisir(self, p, cases, b):
        """Prochaine fabrication possible TOUT DE SUITE : la case du joueur qui attend depuis le plus longtemps ; si aucune n'a ses ressources, un autre
        materiau du meme batiment. -> ((recette, nom, rang de la case ou None), {nom de la case: ce qui manque})."""
        sans, aid = {}, b.get("AID")
        for rang in self.ordre.rangs(p, noms_cases(cases)):
            case = cases[rang]
            rid, nom = self.recette(case["groupe"], case["manuel"]), "%s (%s)" % (nom_mat(case["groupe"]), case["manuel"])
            if rid is None:
                self._dire_une_fois((p, case["groupe"], case["manuel"]), "   %s : %s pas debloque sur le compte, case ignoree."
                                    % (NOMS_PARTIES[p], nom))
                continue
            if self._bloquee(rid):
                sans.setdefault(nom, {})
                continue
            manque = self.manque(rid, aid)
            if not manque:
                return (rid, nom, rang), sans
            sans[nom] = manque
        if sans and p in AUTOMATIQUES and not self._en_chemin(sans, b):
            for manuel in dict.fromkeys(c["manuel"] for c in cases):      # avec les manuels choisis par le joueur
                bons = []
                for g, (partie, cle, _) in MATERIAUX.items():
                    rid = self.recette(g, manuel) if partie == p else None
                    if rid is not None and not self._bloquee(rid) and not self.manque(rid, aid):
                        bons.append(((self.jeu.monnaie(cle) or 0) + self._en_cours(g, b), g, rid))
                if bons:                                    # celui dont le compte a le moins (fabrications en cours comptees)
                    _, g, rid = min(bons)
                    return (rid, "%s (%s)" % (nom_mat(g), manuel), None), sans
        return None, sans

    def _en_chemin(self, sans, b):
        """23/12 : un envoi apporte ce qui manque a une case choisie avant que le batiment n'ait plus rien a faire
        -> noms de ces ressources ("" sinon)."""
        attendus = self.partage.arrivages.get(b.get("KID")) or {}
        if not attendus or lire_file(b) is None:
            return ""
        maintenant = self.horloge()                         # une arrivee passee ne compte plus : ce qu'elle apportait est deja la
        limite = maintenant + min(lignes(b, self.recettes)) - ATTENTE_ENVOI
        for manque in sans.values():
            if manque and all(k in attendus and dispo is not None and maintenant < attendus[k][0] <= limite
                              and dispo + attendus[k][1] >= q for k, (dispo, q) in manque.items()):
                return ", ".join(NOMS_STOCK.get(k, k) for k in manque)
        return ""

    def _en_cours(self, groupe, b):
        """Quantite de ce materiau deja en fabrication ou en attente dans le batiment."""
        crids = [x for f in ("PS", "QS") for x in (b.get(f) or {}).get("CRID") or []] + self.faits
        return sum(self.recettes[x]["gain"] for x in crids if x in self.recettes and self.recettes[x]["groupe"] == groupe)

    async def _batiments(self):
        """Etat des batiments (crin) -> {craftingQueueId: bloc}, None si pas recu."""
        rep = await self._demander("crin", {}, delai=10)
        d = T.json_ou_none(rep[2]) if rep and rep[1] == 0 else None
        if not isinstance(d, dict) or not isinstance(d.get("CAI"), list):
            return None
        self.debloquees = lire_debloquees(d["CAI"]) or self.debloquees
        batiments = {}
        for bloc in d["CAI"]:
            for b in (bloc or {}).get("CBI") or [] if isinstance(bloc, dict) else []:
                if isinstance(b, dict) and isinstance(b.get("CQID"), int):
                    batiments[b["CQID"]] = b
        return batiments

    async def besoins(self):
        """Pour le module transferts (23/12) : ce que les prochaines fabrications choisies depenseront dans leur chateau.
        -> [{"nom", "royaume", "chateau", "fins": voir lignes(), "suite": [({ressource: cout}, duree), ...] dans l'ordre d'attente}] ;
        None si le jeu n'a pas repondu. Une case qui manque d'une monnaie du compte n'y est pas : un envoi n'y changerait rien."""
        batiments = await self._batiments()
        if batiments is None:
            return None
        res = []
        for p, cq in PARTIES.items():
            cases, b = [c for c in (self.cfg.get(p) or {}).get("cases") or [] if c], batiments.get(cq)
            if not cases or lire_file(b) is None or b.get("S") in PAS_FONCTIONNEL or self.refus.get(p, 0) > self.horloge():
                continue
            suite = []
            for rang in self.ordre.rangs(p, noms_cases(cases)):
                case = cases[rang]
                rid = self.recette(case["groupe"], case["manuel"])
                if rid is None or self._bloquee(rid):
                    continue
                r = self.recettes[rid]
                if any((self._stock(k, b.get("AID")) or 0) < q for k, q in r["couts"].items() if k not in RESSOURCES_CHATEAU):
                    continue
                suite.append(({k: q for k, q in r["couts"].items() if k in RESSOURCES_CHATEAU}, max(60, r["duree"])))
            if any(couts for couts, _ in suite):
                res.append({"nom": NOMS_PARTIES[p], "royaume": b.get("KID"), "chateau": b.get("AID"),
                            "fins": lignes(b, self.recettes), "suite": suite})
        return res

    # ------------------------------------------------------------------ cycle
    async def cycle(self):
        batiments = await self._batiments()
        if batiments is None:
            self._dire_une_fois("crin", "   etat des fabrications pas recu : nouvel essai dans 1 min.")
            return 60
        self.dits.pop("crin", None)
        self.ressources, self.simules = {}, {}
        for p, cq in PARTIES.items():
            if self.partage.urgence_prioritaire(self.NOM_MODULE):
                return 5
            cases = [c for c in (self.cfg.get(p) or {}).get("cases") or [] if c]
            if not cases or self.refus.get(p, 0) > self.horloge():
                continue
            b = batiments.get(cq)
            if b is None:
                self._dire_une_fois((p, "abs"), "   %s : batiment absent du compte, rien n'y est fabrique." % NOMS_PARTIES[p])
                continue
            if b.get("S") in PAS_FONCTIONNEL:
                self._dire_une_fois((p, "travaux"), "   %s : batiment en travaux, rien n'y est lance pour l'instant." % NOMS_PARTIES[p])
                continue
            self.dits.pop((p, "travaux"), None)
            if b.get("KID") in tours.royaumes_attaques(self.partage):     # 10/12 : pas pendant un canto programme
                continue
            if (self.cfg.get(p) or {}).get("acheter"):
                b = await self._acheter(p, b, cq)
            etat = lire_file(b)
            if etat is None or etat["libres"] <= 0:
                continue
            if b.get("AID") not in self.ressources and not await self._lire_ressources(b.get("AID")):
                self._dire_une_fois((p, "dcl"), "   %s : ressources du chateau pas recues, rien n'est lance ; nouvel essai dans %s."
                                    % (NOMS_PARTIES[p], duree(PAUSE)))
                continue
            self.dits.pop((p, "dcl"), None)
            await self._remplir(p, b, etat, cases)
        return PAUSE

    async def _lire_ressources(self, aid):
        """Ressources du chateau (dcl), tenues a jour ensuite par grc. -> False si pas recues."""
        rep = await self._demander("dcl", {"CD": 1}, delai=15)
        d = T.json_ou_none(rep[2]) if rep and rep[1] == 0 else None
        for k in (d or {}).get("C") or [] if isinstance(d, dict) else []:
            for a in (k.get("AI") or []) if isinstance(k, dict) else []:
                if isinstance(a, dict) and a.get("AID") == aid:
                    self.ressources[aid] = {r: int(a.get(r) or 0) for r in RESSOURCES_CHATEAU}
                    return True
        return False

    async def _acheter(self, p, b, cq):
        """Achete les emplacements payants pas achetes ou expires (production 1, attente 1 a 3) si les pieces suffisent."""
        etat = lire_file(b)
        if etat is None or etat["payants_actifs"] >= etat["payants"] or self.achat_refuse.get(p, 0) > self.horloge():
            return b
        prix = self.prix.get(cq) or {"production": 5000000, "attente": [500000, 3000000, 6500000]}
        a_faire = [("production", i, prix["production"]) for i in range(etat["production"] + 1, PAYANTS_PRODUCTION + 1)]
        a_faire += [("queue", i, prix["attente"][i - 1] if i - 1 < len(prix["attente"]) else prix["attente"][-1])
                    for i in range(etat["attente"] + 1, PAYANTS_ATTENTE + 1)]
        achetes = []
        for st, i, cout in a_faire:
            pieces = self._stock("C1", b.get("AID"))
            if pieces is None or pieces < cout:
                self._dire_une_fois((p, "achat"), "   %s : %s pour l'emplacement payant (%s pieces) ; nouvel essai plus tard."
                                    % (NOMS_PARTIES[p], "nombre de pieces pas encore connu" if pieces is None else "pas assez de pieces", fmt(cout)))
                continue                                    # les moins chers d'abord quand meme
            if self.simulation:
                self._depenser({"C1": cout}, b.get("AID"), {})
                achetes.append("[SIMULATION] %s %d (%s pieces)" % ("production" if st == "production" else "attente", i, fmt(cout)))
                continue
            rep = await self._demander("crun", {"KID": b.get("KID"), "AID": b.get("AID"), "OID": b.get("OID"), "S": [i], "ST": st},
                                       delai=10)
            nouveau = T.json_ou_none(rep[2]) if rep and rep[1] == 0 else None
            if lire_file(nouveau) is None:
                self.sortie("   %s : achat de l'emplacement payant refuse par le jeu (%s) ; nouvel essai dans %s."
                            % (NOMS_PARTIES[p], "code %s" % rep[1] if rep else "pas de reponse", duree(PAUSE_REFUS)))
                self.achat_refuse[p] = self.horloge() + PAUSE_REFUS
                break
            b = nouveau
            self._depenser({"C1": cout}, b.get("AID"), {"C1": pieces})
            achetes.append("%s %d (%s pieces)" % ("production" if st == "production" else "attente", i, fmt(cout)))
        if achetes:
            self.dits.pop((p, "achat"), None)
            self.sortie("ACHAT %s : emplacement(s) payant(s) %s, pour 7 jours." % (NOMS_PARTIES[p], ", ".join(achetes)))
        return b

    def _sauver_etat(self):
        if not self.fichier:
            return
        try:
            os.makedirs(os.path.dirname(self.fichier), exist_ok=True)
            with open(self.fichier + ".tmp", "w", encoding="utf-8") as f:
                json.dump({"ordre": self.ordre.files}, f)
            os.replace(self.fichier + ".tmp", self.fichier)
        except OSError:                                     # jamais bloquant : au pire, l'ordre repart de la 1re case
            pass

    async def _remplir(self, p, b, etat, cases):
        """Emplacements libres d'un batiment. Rien n'est demande au jeu sans que toutes les ressources soient la."""
        lances, libres, aid, auto = [], etat["libres"], b.get("AID"), False
        self.faits, sans = [], {}                           # faits : lances en simulation
        while libres > 0:
            await self.jeu.vider()                          # derniers stocks envoyes par le jeu
            choix, sans = self._choisir(p, cases, b)
            if choix is None:
                break
            rid, nom, rang = choix
            couts = self.recettes[rid]["couts"]
            avant = {k: self._stock(k, aid) for k in couts}
            if self.simulation:
                self.sortie("[SIMULATION] %s : %s niveau %d%s." % (NOMS_PARTIES[p], nom, self.recettes[rid]["niveau"],
                                                                   " (choix du bot)" if rang is None else ""))
                libres -= 1
                self.faits.append(rid)
            else:
                rep = await self._demander("crst", {"KID": b.get("KID"), "AID": aid, "OID": b.get("OID"), "PWR": 0, "CRID": rid}, delai=10)
                bloc = T.json_ou_none(rep[2]) if rep and rep[1] == 0 else None
                nouveau = lire_file(bloc)
                if nouveau is None:
                    if rep and rep[1] == CODE_PLEIN:        # emplacement pris entre-temps (par toi)
                        sans, libres = {}, 0
                        break
                    self.bloquees[rid] = self.horloge() + PAUSE_REFUS
                    self.sortie("   %s : %s refuse par le jeu (%s) alors que tout etait verifie ; nouvel essai de ce materiau dans %s."
                                % (NOMS_PARTIES[p], nom, "code %s" % rep[1] if rep else "pas de reponse", duree(PAUSE_REFUS)))
                    if sum(self._bloquee(r) and MATERIAUX[self.recettes[r]["groupe"]][0] == p for r in self.bloquees) >= 2:
                        self.refus[p] = self.horloge() + PAUSE_REFUS      # deux materiaux refuses : tout le batiment attend
                    break                                   # pas d'essais a la chaine : la suite au passage suivant
                b, libres = bloc, nouveau["libres"]
                self.nb_fabrications += 1
                lances.append("%s niv %d%s" % (nom, self.recettes[rid]["niveau"], " [choix du bot]" if rang is None else ""))
            self._depenser(couts, aid, avant)
            if rang is None:
                auto = True
            else:
                self.ordre.lancee(p, noms_cases(cases), rang)
                self._sauver_etat()
        if lances:
            self.sortie("MATERIAUX %s : %s." % (NOMS_PARTIES[p], ", ".join("%d x %s" % (lances.count(x), x) for x in dict.fromkeys(lances))))
        # une ligne quand la situation change (pas a chaque passage parce que les stocks bougent)
        manques = {n: m for n, m in sans.items() if m}
        sujet = sorted((n, sorted(m)) for n, m in manques.items())
        texte = " ; ".join("%s : %s" % (n, texte_manque(m)) for n, m in manques.items())
        if auto and manques:
            self._dire_une_fois((p, "auto"), "   %s : pas assez pour tes cases (%s) ; en attendant, le bot fabrique ce qu'il peut."
                                % (NOMS_PARTIES[p], texte), sujet)
        elif not sans:
            self.dits.pop((p, "auto"), None)
        chemin = self._en_chemin(sans, b) if libres > 0 and manques else ""
        if chemin:
            self._dire_une_fois((p, "sans"), "   %s : %d emplacement(s) libre(s), gardes pour tes cases : un envoi apporte bientot : %s."
                                % (NOMS_PARTIES[p], libres, chemin), "chemin")
        elif libres > 0 and manques:
            self._dire_une_fois((p, "sans"), "   %s : %d emplacement(s) libre(s) mais pas assez de ressources (%s) ; rien n'est demande au "
                                "jeu, le bot reprend quand il y a assez." % (NOMS_PARTIES[p], libres, texte), sujet)
        elif lances:
            self.dits.pop((p, "sans"), None)


def texte_manque(manque):
    return ", ".join("stock de %s pas encore donne par le jeu" % NOMS_STOCK.get(k, k) if v is None
                     else "%s %s/%s" % (NOMS_STOCK.get(k, k), fmt(v), fmt(q)) for k, (v, q) in manque.items())


def fmt(n):
    return f"{int(n):,}".replace(",", " ")


# ============================================================================== branchement dans le lanceur commun (src/bot.py)
LANCEUR_NOM = "materiaux"
LANCEUR_ETIQUETTE = "MATER"
LANCEUR_CLE = ModuleMateriaux.NOM_MODULE
LANCEUR_PRIORITE = 50


def lanceur_config(args, lire=None, sortie=print):
    cfg = tours.lire_config().get(RUBRIQUE)
    if not cfg or not config_valide(cfg):
        raise ArretModule("Module materiaux : reglages absents ou incomplets. Regle-le dans l'interface (page Materiaux), puis "
                          "relance.")
    cfg = dict(cfg)
    cfg["commandants"] = []
    sortie("")
    sortie("CONFIGURATION ENREGISTREE :")
    for ligne in resume_config(cfg):
        sortie("  - " + ligne)
    return cfg


def lanceur_ressources(cfg, sortie=print):
    try:
        recettes, prix = charger_recettes()
    except (OSError, ValueError, KeyError) as e:
        raise ArretModule("Module materiaux : recettes illisibles (captures/items.json) : %s" % e)
    return {"recettes": recettes, "prix": prix}


async def lanceur_demarrer(jeu, cfg, ressources, args, partage, sortie=print, lire=None):
    return ModuleMateriaux(jeu, cfg, ressources["recettes"], ressources.get("prix"), partage=partage, sortie=sortie,
                           simulation=args.simulation, fichier=None if args.simulation else FICHIER_ETAT)
