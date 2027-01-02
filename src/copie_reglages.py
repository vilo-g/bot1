"""
copie_reglages.py : copie les reglages de modules d'un compte du jeu vers un autre compte du MEME joueur. Les commandants sont copies ; ne sont jamais copies, car ils n'ont de sens que sur un seul compte :
  - les coordonnees (tour a monter, camps d'evenement, joueur protege du Khan) : le compte garde les siennes, sinon elles sont a remplir ;
  - les numeros de chateaux (« chateau principal » et « avant-poste 1 a 3 » sont copies) ;
  - le total de rubis accepte pour le camp de Berimond : le camp est copie, mais decoche s'il coute des rubis ;
  - le pseudo, le mot de passe, les modules coches et les options de lancement.
"""
import copy
import time

MODULES = ("tours", "montee", "evenements", "khan", "daimyo", "berimond", "iles", "forteresses", "achats", "defense", "transferts", "recrutement", "materiaux")
GENRES = ("nomades", "samourais", "corbeaux")
SANS = {"montee": "la position de la tour", "evenements": "la position du camp", "khan": "la position du joueur protégé"}


def regles(config, module):
    """Ce module a-t-il des reglages enregistres ?"""
    c = config.get("evenements" if module == "khan" else module)
    if not isinstance(c, dict) or not c:
        return False
    if module == "khan":
        return isinstance(c.get("khan"), dict) and bool(c["khan"])
    if module == "evenements":
        return any(isinstance(c.get(g), dict) and c[g] for g in GENRES)
    return True


def _depart(c, tours_source, permis):
    """Chateau de depart utilise par la source, s'il a un sens sur un autre compte ; sinon le chateau principal."""
    v = c.get("depart") or ((tours_source or {}).get("chateaux") or {}).get("0")
    return v if v in permis else "principal"


def _position(neuf, vieux):
    """Garde la position du compte qui recoit -> False s'il n'en a pas."""
    for k in ("x", "y"):
        neuf.pop(k, None)
    if isinstance(vieux, dict) and all(type(vieux.get(k)) is int for k in ("x", "y")):
        neuf.update(x=vieux["x"], y=vieux["y"])
        return True
    return False


def copier(source, cible, modules, interface, compte_neuf=False):
    """compte_neuf : le compte qui recoit n'est pas celui de ce programme (rien de construit a Berimond). source, cible : config.json des deux comptes. -> (nouvelle config de la cible, modules copies, modules pas regles, remarques [module, texte])."""
    permis = interface.tours.DEPARTS_VERT
    source, res = copy.deepcopy(source), copy.deepcopy(cible)
    ts = copy.deepcopy(source["tours"]) if isinstance(source.get("tours"), dict) else {}      # (a part : source["tours"] change plus bas)
    faits, vides, notes = [], [], []
    if "tours" in modules and regles(source, "tours"):       # un module sans chateau de depart suit celui des tours : son choix actuel est fige
        res.update(copy.deepcopy(interface.figer_departs(res)))
    for m in [x for x in MODULES if x in modules]:
        if not regles(source, m):
            vides.append(m)
            continue
        faits.append(m)
        if m in ("evenements", "khan"):
            s, d = source["evenements"], res.get("evenements") if isinstance(res.get("evenements"), dict) else {}
            d = res["evenements"] = dict(d)
            if m == "evenements" and "actif" in s:
                d["actif"] = s["actif"]
            manque = False
            for g in GENRES if m == "evenements" else ("khan",):
                if not isinstance(s.get(g), dict) or not s[g]:
                    continue
                n, vieux = s[g], d.get(g)
                n["depart"] = _depart(n, ts, permis)
                if g in ("nomades", "samourais"):
                    manque |= not _position(n, vieux) and g == (s.get("actif") if s.get("actif") in GENRES else "nomades")
                if g == "khan" and isinstance(n.get("defense"), dict):
                    n["defense"]["abri"] = abri = {}
                    v = vieux.get("defense") if isinstance(vieux, dict) else None
                    manque |= not _position(abri, v.get("abri") if isinstance(v, dict) else None) and n.get("declencher") is True
                d[g] = n
            if manque:
                notes.append([m, SANS[m] + " est à remplir."])
            continue
        n, vieux = source[m], res.get(m) if isinstance(res.get(m), dict) else {}
        n.pop("chateaux", None)
        if isinstance(vieux.get("chateaux"), dict):
            n["chateaux"] = vieux["chateaux"]
        if m == "tours":
            n["chateaux"] = dict(n.get("chateaux") or {}, **{"0": _depart({}, ts, permis)})
        elif m == "achats":
            n["depart"] = _depart(n, ts, permis)
        elif m == "montee":
            n["depart"] = _depart(n, ts, permis)
            if _position(n, vieux):                          # sa tour, donc son monde, et un niveau qui existe dans ce monde
                if vieux.get("kid") != n.get("kid"):
                    n["kid"], n["niveau_vise"] = vieux.get("kid"), vieux.get("niveau_vise")
                notes.append([m, "ta tour est gardée (sa position et son monde)."])
            else:
                notes.append([m, SANS[m] + " est à remplir."])
        elif m in ("berimond", "iles") and isinstance(n.get("recharge"), dict) and n["recharge"].get("depart"):
            n["recharge"]["depart"] = _depart(n["recharge"], None, permis)
        elif m == "daimyo" and isinstance(n.get("attaque"), dict):
            n["attaque"]["depart"] = _depart(n["attaque"], None, permis)
        if m == "berimond" and isinstance(n.get("camp"), dict) and n["camp"].get("actif"):
            c, cout = n["camp"], None
            try:
                cout = interface.berimond.cout_rubis(c, None if compte_neuf else interface.berimond.lire_etat().get("camp"), interface.catalogue_berimond())
            except (KeyError, TypeError, ValueError, IndexError, AttributeError):
                pass
            if cout == 0:
                c["rubis_max"], c["id"] = 0, round(time.time(), 1)
            else:
                c.update(actif=False, rubis_max=0)
                notes.append([m, "le camp est copié mais décoché : coche-le toi-même pour accepter son total de rubis."])
        res[m] = n
    return res, faits, vides, notes
