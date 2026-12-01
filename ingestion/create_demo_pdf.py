"""Regenerate the synthetic text PDF. Requires reportlab (authoring only)."""

from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "data/corpus/public/guide_visiteurs.pdf"


def main() -> None:
    styles = getSampleStyleSheet()
    styles.add(
        ParagraphStyle(
            "BodyFR",
            fontName="Helvetica",
            fontSize=11,
            leading=17,
            textColor=colors.HexColor("#233347"),
            spaceAfter=12,
        )
    )
    document = SimpleDocTemplate(
        str(OUTPUT),
        pagesize=(210 * mm, 297 * mm),
        rightMargin=22 * mm,
        leftMargin=22 * mm,
        topMargin=22 * mm,
        bottomMargin=22 * mm,
        title="Guide des visiteurs - Atlas Nova Services",
        author="Atlas Nova Services (fictif)",
    )
    story = [
        Paragraph("ATLAS NOVA SERVICES", styles["Heading2"]),
        Paragraph("Guide des visiteurs", styles["Title"]),
        Paragraph("Document public | Version 1.0 | 26 novembre 2026", styles["BodyFR"]),
        Spacer(1, 8 * mm),
    ]
    sections = [
        (
            "1. Arrivée et badge",
            (
                "À l'arrivée au Campus Atlas, le visiteur indique son nom et "
                "son interlocuteur à l'accueil. Un badge temporaire portant la mention VISITEUR est "
                "remis pour la durée du rendez-vous. Le badge reste visible dans les espaces communs."
            ),
        ),
        (
            "2. Accompagnement",
            (
                "Le visiteur est accompagné par son interlocuteur dans les zones "
                "de travail. Les locaux techniques et les archives RH sont exclus du parcours. "
                "Une réservation de salle ne donne aucun droit d'accès à ces zones."
            ),
        ),
        (
            "3. Photos et équipements",
            (
                "Toute photographie nécessite l'accord de l'interlocuteur "
                "et ne doit montrer ni écran de travail ni document interne. Aucun équipement personnel "
                "n'est branché au réseau filaire. Une présentation peut être transmise à l'avance à "
                "l'organisateur, sans données sensibles."
            ),
        ),
        (
            "4. Départ",
            (
                "Le visiteur remet son badge à l'accueil avant de quitter le Campus Atlas. "
                "Un objet oublié est signalé à accueil@atlasnova.example en précisant la date et la "
                "salle visitée. L'accueil conserve les objets trouvés pendant quinze jours calendaires."
            ),
        ),
    ]
    for heading, body in sections:
        story.extend(
            [Paragraph(heading, styles["Heading2"]), Paragraph(body, styles["BodyFR"])]
        )
    story.extend(
        [
            Spacer(1, 6 * mm),
            Paragraph(
                "Entreprise et procédures fictives. Support pédagogique pour la validation "
                "d'un parseur PDF texte ; aucune donnée personnelle réelle.",
                styles["BodyFR"],
            ),
        ]
    )

    def footer(canvas, doc):
        canvas.setFont("Helvetica", 9)
        canvas.setFillColor(colors.HexColor("#536477"))
        canvas.drawString(22 * mm, 13 * mm, "PUBLIC | Corpus synthétique EKI")
        canvas.drawRightString(188 * mm, 13 * mm, f"Page {doc.page}")

    document.build(story, onFirstPage=footer, onLaterPages=footer)
    print(OUTPUT)


if __name__ == "__main__":
    main()
