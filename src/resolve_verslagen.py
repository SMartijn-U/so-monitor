import json
from pathlib import Path

from resolve_kamerstuknummers import (
    resolve_kamerstuknummer,
)


INPUT_PATH = Path(
    "data/verslagen_verwerkt.json"
)

OUTPUT_PATH = Path(
    "data/verslagen_met_zaken.json"
)


def resolve_verslag(verslag):
    """
    Resolveert alle Kamerstuknummers van één verslag naar
    daadwerkelijke Zaken.

    Er wordt bewust geen bovenliggende zaakroute gebruikt.
    Daarom krijgt resolve_kamerstuknummer() een minimale
    structuur zonder bestaande zaken mee.
    """

    resultaat = dict(verslag)

    resoluties = []
    unieke_zaken = {}

    # Expliciet lege zakenlijst, zodat de resolver niet via
    # een bovenliggende zaak kan matchen.
    resolver_context = {
        "zaken": []
    }

    for kamerstuknummer in verslag.get(
        "geagendeerde_kamerstuknummers",
        [],
    ):
        resolutie = resolve_kamerstuknummer(
            inbreng=resolver_context,
            kamerstuknummer=kamerstuknummer,
        )

        resoluties.append(
            resolutie
        )

        if resolutie.get("status") != "resolved":
            continue

        for match in resolutie.get(
            "matches",
            [],
        ):
            zaak_id = match.get(
                "zaak_id"
            )

            if not zaak_id:
                continue

            if zaak_id not in unieke_zaken:
                unieke_zaken[
                    zaak_id
                ] = {
                    "zaak_id": zaak_id,
                    "zaaknummer": match.get(
                        "zaaknummer"
                    ),
                    "soort": match.get(
                        "soort"
                    ),
                    "titel": match.get(
                        "titel"
                    ),
                    "onderwerp": match.get(
                        "onderwerp"
                    ),
                    "vergaderjaar": match.get(
                        "vergaderjaar"
                    ),
                    "kamerstuknummers": [],
                }

            unieke_zaken[
                zaak_id
            ]["kamerstuknummers"].append(
                kamerstuknummer
            )

    for zaak in unieke_zaken.values():
        zaak[
            "kamerstuknummers"
        ] = list(
            dict.fromkeys(
                zaak["kamerstuknummers"]
            )
        )

    resultaat[
        "kamerstuk_resoluties"
    ] = resoluties

    resultaat[
        "geagendeerde_zaken"
    ] = list(
        unieke_zaken.values()
    )

    return resultaat


def print_diagnostiek(verslag):
    print()
    print("=" * 80)

    print(
        f"Documentnummer : "
        f"{verslag.get('documentnummer')}"
    )

    print(
        f"Onderwerp      : "
        f"{verslag.get('onderwerp')}"
    )

    print()
    print("Opgeloste zaken:")

    zaken = verslag.get(
        "geagendeerde_zaken",
        [],
    )

    if not zaken:
        print("  NIETS")

    for zaak in zaken:
        print()
        print(
            f"  Zaaknummer : "
            f"{zaak.get('zaaknummer')}"
        )

        print(
            f"  Soort      : "
            f"{zaak.get('soort')}"
        )

        print(
            f"  Onderwerp  : "
            f"{zaak.get('onderwerp')}"
        )

        print(
            "  Kamerstuk  : "
            + ", ".join(
                zaak.get(
                    "kamerstuknummers",
                    [],
                )
            )
        )

    problemen = [
        resolutie
        for resolutie in verslag.get(
            "kamerstuk_resoluties",
            [],
        )
        if resolutie.get(
            "status"
        ) != "resolved"
    ]

    if problemen:
        print()
        print("Niet opgeloste nummers:")

        for resolutie in problemen:
            print(
                f"  "
                f"{resolutie.get('kamerstuknummer')}"
                f" -> "
                f"{resolutie.get('status')}"
            )


def main():
    if not INPUT_PATH.exists():
        raise FileNotFoundError(
            f"Inputbestand ontbreekt: "
            f"{INPUT_PATH}."
        )

    with INPUT_PATH.open(
        "r",
        encoding="utf-8",
    ) as bestand:
        verslagen = json.load(
            bestand
        )

    resultaten = []

    for index, verslag in enumerate(
        verslagen,
        start=1,
    ):
        print(
            f"\n[{index}/{len(verslagen)}] "
            "Verslag resolveren..."
        )

        verwerkt = resolve_verslag(
            verslag
        )

        resultaten.append(
            verwerkt
        )

        print_diagnostiek(
            verwerkt
        )

    OUTPUT_PATH.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with OUTPUT_PATH.open(
        "w",
        encoding="utf-8",
    ) as bestand:
        json.dump(
            resultaten,
            bestand,
            ensure_ascii=False,
            indent=2,
        )

    resoluties = [
        resolutie
        for verslag in resultaten
        for resolutie in verslag.get(
            "kamerstuk_resoluties",
            [],
        )
    ]

    print()
    print("=" * 80)
    print("SAMENVATTING")
    print("=" * 80)

    print(
        f"verslagen: {len(resultaten)}"
    )

    print(
        "resolved: "
        + str(
            sum(
                1
                for item in resoluties
                if item.get(
                    "status"
                ) == "resolved"
            )
        )
    )

    print(
        "niet_resolved: "
        + str(
            sum(
                1
                for item in resoluties
                if item.get(
                    "status"
                ) != "resolved"
            )
        )
    )

    print(
        "verslagen_met_zaken: "
        + str(
            sum(
                1
                for item in resultaten
                if item.get(
                    "geagendeerde_zaken"
                )
            )
        )
    )

    print()
    print(
        f"Klaar. Resultaat opgeslagen in "
        f"{OUTPUT_PATH}"
    )


if __name__ == "__main__":
    main()
