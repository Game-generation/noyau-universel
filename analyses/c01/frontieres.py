"""Observations descriptives. Les états retouchés sont isolés des parcours normaux."""

from fractions import Fraction
import json

from noyau import codec
from noyau.contracts import ContractError, INT64_MAX
from noyau.delivery import ScheduledCommands
from noyau.temporal import Clock, EventQueue
from noyau.values import Quantity, Unit

from .modele import CLOCK, MODEL, command, ident, session


def status(action):
    try:
        action()
    except ContractError as error:
        return error.code
    return "ok"


def checkpoint_revisions():
    # Deux livraisons à la même date. Une seule confirmation par lot serait
    # permise dans EventQueue, alors que C01c ne confirme qu'une entrée à la fois.
    s = session()
    at = CLOCK.instant(5)
    for i, key in enumerate(("a", "b")):
        s.schedule(command(key, i), at)
    for _ in range(2):
        s.acknowledge(s.process_next(at).command_id)
    altered = s.export_state()
    original = altered["queue"]["revision"]
    altered["queue"]["revision"] = "3"
    empty = session().export_state()
    empty["queue"]["revision"] = str(INT64_MAX)
    result = {
        "revision_obtenue": original,
        "revision_modifiee": altered["queue"]["revision"],
        "import_file_seule": status(lambda: EventQueue.from_state(altered["queue"])),
        "import_composition": status(lambda: ScheduledCommands.from_state(altered, MODEL)),
        "import_vide_revision_max": status(lambda: ScheduledCommands.from_state(empty, MODEL)),
    }
    if result["import_vide_revision_max"] == "ok":
        restored = ScheduledCommands.from_state(empty, MODEL)
        result["premier_ajout"] = status(lambda: restored.schedule(command("a", 0), at))
    return result


def same_tick():
    at = CLOCK.instant(5)
    s = session()
    s.schedule(command("a", 0), at, 0)
    s.acknowledge(s.process_next(at).command_id)
    before = s.query_state()
    rank = s.schedule(command("b", 1), at, 0)
    return {
        "rang_meme_phase_apres_acquittement": rank,
        "vue_identique_apres_ajout": before == s.query_state(),
        "frontiere": s.query_state()["acknowledged_until"].ticks,
        "resultat_en_cours": s.pending_outcome() is not None,
        "avance_au_meme_tic": status(lambda: s.advance_to(at)),
        "encore_a_traiter": s.process_next(at).command_id.value,
    }


def frozen_revision(limit):
    s = session(max_entries=limit)
    at = CLOCK.instant(3)
    s.schedule(command("a", 0), at)
    s.schedule(command("b", 0), at)
    s.acknowledge(s.process_next(at).command_id)
    before = codec.dumps(s.export_state())
    second = status(lambda: s.process_next(at))
    unchanged = before == codec.dumps(s.export_state())
    cancelled = s.cancel(ident("b"))
    retry = status(lambda: s.schedule(command("c", 1), at, 1))
    if retry == "ok":
        s.acknowledge(s.process_next(at).command_id)
    return {"places": limit, "deuxieme": second, "etat_intact": unchanged,
            "annulation": cancelled, "nouvelle_intention": retry,
            "compteur_final": s.query_state()["state"]}


def clocks():
    first = Clock(ident("id"), ident("epoch1"), Fraction(1, 120))
    second = Clock(ident("id"), ident("epoch2"), 1)
    duration = first.duration(120)
    return {"meme_instant_echange": first.instant(120).to_wire() == second.instant(120).to_wire(),
            "secondes_source": str(first.seconds(duration)),
            "secondes_autre_definition": str(second.seconds(duration))}


def arithmetic():
    small = Quantity(2, Unit(ident("unit"), ident("dimension")))
    large = Quantity(INT64_MAX - 1, Unit(ident("double"), ident("dimension"), 2))
    return {"unite_simple_a_gauche": status(lambda: small + large),
            "valeur_en_unite_double_a_gauche": str((large + small).value)}


def nodes(obj):
    if type(obj) is dict:
        return 1 + len(obj) + sum(map(nodes, obj.values()))
    if type(obj) is list:
        return 1 + sum(map(nodes, obj))
    return 1


def node_budget():
    s = session()
    settled = [nodes(s.export_state())]
    inflight = []
    for i in range(3):
        at = CLOCK.instant(i + 1)
        s.schedule(command(f"cmd-{i:04d}", i), at)
        outcome = s.process_next(at)
        inflight.append(nodes(s.export_state()))
        s.acknowledge(outcome.command_id)
        settled.append(nodes(s.export_state()))
    return {"plafond": codec.MAX_NODES, "apres_acquittement_0_a_3": settled,
            "avant_acquittement_1_a_3": inflight}


if __name__ == "__main__":
    print(json.dumps({
        "revisions_sur_copies_modifiees": checkpoint_revisions(),
        "meme_tic": same_tick(),
        "conflit": [frozen_revision(2), frozen_revision(3)],
        "horloges_incompatibles_declarees_par_hote": clocks(),
        "addition_bornee": arithmetic(),
        "noeuds": node_budget(),
    }, ensure_ascii=False, indent=2))
