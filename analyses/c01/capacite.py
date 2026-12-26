"""Tester une limite en construisant directement un préfixe de schéma C01c v1."""

import json

from noyau import codec
from noyau.commands import AcceptedReceipt
from noyau.contracts import ContractError
from noyau.delivery import COMMAND_KIND, ScheduledCommands
from noyau.temporal import ScheduledItem, ScheduledRecord

from .frontieres import nodes
from .modele import CLOCK, MODEL, command, session


def prefix(n):
    """Document synthétique, sans revendiquer l'exécution de n transitions."""
    data = session().export_state()
    queue, owner = data["queue"], data["owner"]
    for i in range(n):
        cmd = command(f"cmd-{i:04d}", i)
        item = ScheduledItem(cmd.id, CLOCK.instant(i + 1), 0, cmd.target,
                             COMMAND_KIND, cmd.to_wire(), cmd.origin)
        queue["records"].append(ScheduledRecord(item, i, "delivered").to_wire())
        owner["receipts"].append(AcceptedReceipt(cmd, i, i + 1, i + 1).to_wire())
    queue.update(revision=str(2 * n), next_rank=str(n), now=CLOCK.instant(n).to_wire(),
                 phase="0", cursor_rank=str(n - 1), delivered_at_tick="1")
    owner.update(revision=str(n), state=n)
    return data


def apply_next(subject, i):
    at = CLOCK.instant(i + 1)
    subject.schedule(command(f"cmd-{i:04d}", i), at)
    subject.acknowledge(subject.process_next(at).command_id)


def main():
    sample = session()
    for i in range(3):
        apply_next(sample, i)
        if codec.dumps(sample.export_state()) != codec.dumps(prefix(i + 1)):
            raise RuntimeError("Schéma synthétique incompatible")
    state = prefix(418)
    subject = ScheduledCommands.from_state(codec.loads(codec.dumps(state)), MODEL)
    apply_next(subject, 418)
    before = subject.export_state()
    frozen = codec.dumps(before)
    if frozen != codec.dumps(prefix(419)):
        raise RuntimeError("Écart après l'opération réelle")
    try:
        subject.schedule(command("cmd-0419", 419), CLOCK.instant(420))
    except ContractError as error:
        status = error.code
    else:
        status = "ok"
    print(json.dumps({
        "prefixes_identiques_aux_parcours_reels": [1, 2, 3],
        "longueur_prefixe_synthetique_charge": 418,
        "compteur_apres_cycle_reel": subject.query_state()["state"],
        "noeuds_apres_419": nodes(before),
        "octets_apres_419": len(frozen.encode("utf-8")),
        "plafond_entrees": before["queue"]["max_entries"],
        "admission_420": status,
        "etat_intact_apres_tentative": frozen == codec.dumps(subject.export_state()),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
