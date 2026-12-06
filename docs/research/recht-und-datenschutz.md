# Songs2Anki: Urheberrecht, Nutzungsbedingungen und Datenschutz

**Stand:** 2026-09-29

> **Keine Rechtsberatung.** Dies ist eine Recherche in Primärquellen (Gesetze, Urteile, offizielle Bedingungen), damit du Risiken einschätzen kannst.
> Vor einer öffentlichen Version solltest du eine Fachanwältin oder einen Fachanwalt für Urheber- und Medienrecht fragen.
> Mit **„Einschätzung“** markierte Stellen sind meine Auslegung und stehen so nicht in der Quelle. Mit **„nicht verifiziert“** markierte Stellen konnte ich nicht in einer Primärquelle prüfen.

---

## Kurzfassung

**Legende:** 🟢 erlaubt bzw. geringes Risiko · 🟡 Grauzone oder mit Maßnahmen gut lösbar · 🔴 so nicht erlaubt, hohes Risiko oder praktisch nicht machbar

| Thema | a) privat, lokal | b) geschlossene Beta (~100) | c) öffentlich | Warum (kurz) |
|---|---|---|---|---|
| Vollständige Liedtexte speichern und anzeigen | 🟢 | 🔴 | 🔴 | Privatkopie (§ 53 UrhG) gilt nur privat. ~100 Personen ohne persönliche Beziehung zu dir sind „Öffentlichkeit“ (§ 15 Abs. 3 UrhG), also öffentliche Zugänglichmachung (§ 19a) ohne Lizenz. |
| Zeilen-Übersetzungen im **gemeinsamen** Katalog | 🟢 | 🔴 | 🔴 | Eine Übersetzung ist eine Bearbeitung. Du darfst sie herstellen, aber nur mit Zustimmung veröffentlichen oder verwerten (§ 23 Abs. 1 UrhG). |
| Einzelne Liedzeile auf der Karte als „Zitat“ | 🟢 (nicht nötig) | 🟡 bis 🔴 | 🔴 | Ein Zitat braucht eine Belegfunktion für *eigene* Aussagen. Eine Lernkarte hat die nicht. Karten zu allen Zeilen ergeben zusammen den ganzen Text. |
| Gemeinsames **Wörterbuch** (Wort → Bedeutung, Grundform) | 🟢 | 🟢 | 🟢 | Einzelne Wörter sind urheberrechtlich nicht geschützt (EuGH Infopaq, Rn. 46). |
| LRCLIB als Lyrics-Quelle | 🟢 | 🟡 | 🔴 | Die API ist offen, aber LRCLIB nennt **keine Lizenz** für die Texte und kann dir auch keine geben. |
| YouTube-Music-Lyrics über `ytmusicapi` | 🟡 | 🔴 | 🔴 | Inoffizielle API, verstößt gegen die YouTube-Bedingungen. Die Texte sind von Musixmatch lizenziert (für YouTube, nicht für dich). |
| YouTube-Playlists über `yt-dlp` oder Scraping | 🟡 | 🔴 | 🔴 | Scraping ist in YouTube-AGB und Developer Policies verboten. Die offizielle Data API ist erlaubt, aber mit einer 30-Tage-Speicherregel. |
| Spotify Web API | 🟢 | 🔴 | 🔴 | Development Mode: maximal 5 Nutzer, Premium nötig. Neue Apps bekommen keine ISRC und keine Inhalte fremder Playlists. Extended Mode gibt es nur für Firmen mit mindestens 250.000 MAU. |
| Spotify-Embed oder Webseite scrapen | 🟡 | 🔴 | 🔴 | Ausdrücklich verboten (Developer Terms und Nutzerrichtlinien). |
| Apple Music API (MusicKit) | 🟡 | 🟡 | 🔴 | Nur erlaubt, um Nutzern Zugang zu *ihrem Apple-Music-Abo* zu geben. Metadaten dürfen nicht getrennt von Wiedergabe oder Playlist-Verwaltung genutzt werden. |
| iTunes Search API (Lookup von Titel/Artist) | 🟢 | 🟡 | 🟡 | Für Lookups gedacht. Vorschauen und Cover sind nur zur Werbung für den Store erlaubt. Keine ISRC. |
| Deezer API | 🟢 | 🟡 | 🔴 | Nur nicht-kommerziell und „strictly private use within a family scope“. |
| Titel/Artist/ISRC über **MusicBrainz** | 🟢 | 🟢 | 🟢 | Kerndaten stehen unter CC0 (gemeinfrei). Rate-Limit und User-Agent beachten. |
| Impressum | 🟢 (nicht nötig) | 🟡 (Pflicht: Name + Anschrift) | 🟡 (Pflicht, voll nach § 5 DDG) | Einfach zu erfüllen, aber nötig, sobald die App nicht mehr rein privat ist. |
| Datenschutzerklärung, AVV, Verarbeitungsverzeichnis | 🟢 (DSGVO gilt nicht) | 🟡 | 🟡 | Ab der Beta nötig. Mit Vorlagen gut machbar. |
| Groq: **nur** Liedzeilen senden | 🟢 | 🟢 (DSGVO) / 🟡 (Urheberrecht) | 🟢 (DSGVO) / 🟡 (Urheberrecht) | Liedtexte sind keine personenbezogenen Daten. Aber du versicherst Groq vertraglich, dass du die Rechte an den Eingaben hast. |
| Nutzerdaten in USA/Singapur (Supabase, Groq) | 🟢 | 🟡 | 🟡 | Weder Groq noch Supabase stehen auf der offiziellen DPF-Liste. Beide bieten Standardvertragsklauseln (SCC) an. |

**Das Wichtigste in drei Sätzen:**
1. Das größte Risiko ist nicht die Technik, sondern das **Teilen**: ein gemeinsamer Katalog mit vollständigen Liedtexten und Zeilen-Übersetzungen ist ab der Beta eine öffentliche Zugänglichmachung und braucht eine Lizenz.
2. **Spotify fällt für mehr als 5 Nutzer praktisch weg.** Als Einzelperson bekommst du keinen Extended Mode. YouTube-Scraping und `ytmusicapi` verstoßen gegen die Bedingungen.
3. Für die Beta ist der sichere Weg: **Lyrics bleiben beim Nutzer** (jeder holt oder fügt seinen Text selbst ein, privat gespeichert). Geteilt werden nur ungeschützte Daten: das Wörterbuch und Metadaten aus MusicBrainz.

---

## 1. Urheberrecht (DE/EU): Liedtexte und Übersetzungen

### 1.1 Sind Liedtexte geschützt – auch einzelne Zeilen?

- Liedtexte sind **Sprachwerke** (§ 2 Abs. 1 Nr. 1 UrhG). Geschützt sind nur „persönliche geistige Schöpfungen“ (§ 2 Abs. 2 UrhG). Quelle: [§ 2 UrhG](https://www.gesetze-im-internet.de/urhg/__2.html)
- **Einzelne Wörter** sind nicht geschützt: „Wörter als solche stellen somit keine vom Schutz erfassten Bestandteile dar.“ Quelle: [EuGH C‑5/08 Infopaq, Rn. 46](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:62008CJ0005)
- **Kurze Textstücke können geschützt sein.** Schon ein Auszug aus **elf aufeinanderfolgenden Wörtern** kann eine Vervielfältigung sein, wenn er „die eigene geistige Schöpfung des Urhebers zum Ausdruck bringt“. Quelle: [EuGH Infopaq, Rn. 47–48](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:62008CJ0005)
  → **Einschätzung:** Eine typische Liedzeile (5–15 Wörter) kann also geschützt sein. Banale Zeilen („I love you, baby“) eher nicht. Das ist eine Einzelfallfrage.
- **Schutzdauer:** 70 Jahre nach dem Tod des Urhebers. Quelle: [§ 64 UrhG](https://www.gesetze-im-internet.de/urhg/__64.html). Sehr alte Lieder (z. B. Volkslieder) können frei sein.

### 1.2 Welche Rechte berührt die App?

- **Vervielfältigung** (§ 16 UrhG): jede Kopie, „gleichviel ob vorübergehend oder dauerhaft“. Dazu gehören Speichern in der DB, Abruf von LRCLIB und Senden an Groq. Quelle: [§ 16 UrhG](https://www.gesetze-im-internet.de/urhg/__16.html)
- **Öffentliche Zugänglichmachung** (§ 19a UrhG): das Werk der Öffentlichkeit so zugänglich machen, „dass es Mitgliedern der Öffentlichkeit von Orten und zu Zeiten ihrer Wahl zugänglich ist“. Genau das macht eine Web-App mit gemeinsamem Katalog. Quelle: [§ 19a UrhG](https://www.gesetze-im-internet.de/urhg/__19a.html); EU-Grundlage: [Art. 3 Abs. 1 RL 2001/29/EG](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:32001L0029)
- **Wann ist etwas „öffentlich“?** „Zur Öffentlichkeit gehört jeder, der nicht mit demjenigen, der das Werk verwertet, oder mit den anderen Personen, denen das Werk … zugänglich gemacht wird, durch persönliche Beziehungen verbunden ist.“ Quelle: [§ 15 Abs. 3 UrhG](https://www.gesetze-im-internet.de/urhg/__15.html)
  - Der EuGH verlangt für „Öffentlichkeit“ eine „unbestimmte Zahl möglicher Adressaten“ und „recht viele Personen“. Gemeint sind „Personen allgemein“, also nicht eine „private Gruppe“. Man zählt auch, wie viele Personen **nacheinander** Zugang haben. Quelle: [EuGH C‑117/15 Reha Training, Rn. 41–44](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:62015CJ0117)
- **Übersetzungen** sind Bearbeitungen (§ 3 UrhG). Bearbeitungen „dürfen nur mit Zustimmung des Urhebers veröffentlicht oder verwertet werden“ (§ 23 Abs. 1 S. 1 UrhG). Das **Herstellen** der Übersetzung ist bei Sprachwerken **nicht** zustimmungspflichtig. Die Ausnahmen in § 23 Abs. 2 betreffen nur Film, bildende Kunst, Baukunst und Datenbankwerke. Quellen: [§ 3 UrhG](https://www.gesetze-im-internet.de/urhg/__3.html), [§ 23 UrhG](https://www.gesetze-im-internet.de/urhg/__23.html)
  - Die GEMA sagt es ausdrücklich für Liedtexte: Die Einwilligung des Dichters bzw. Verlegers ist nötig, „dass der Liedertext übersetzt wird“ (bezogen auf Veröffentlichung/Verwertung). Quelle: [GEMA, Information „Schutzfähige Bearbeitungen“, S. 2](https://www.gema.de/fileadmin/user_upload/Musikurheber/Informationen/information_schutzfaehige_bearbeitungen.pdf)
  - Eine LLM-Übersetzung ist mangels menschlicher Schöpfung wohl nicht selbst geschützt. Das ändert aber nichts daran, dass sie den Originaltext bearbeitet (**Einschätzung**).

### 1.3 Welche Ausnahmen (Schranken) kommen in Frage?

**Wichtig vorab:** Die Ausnahmen in Art. 5 der InfoSoc-Richtlinie sind **abschließend** („erschöpfend“). Auch Grundrechte wie die Informationsfreiheit schaffen keine zusätzlichen Ausnahmen. Quelle: [EuGH C‑469/17 Funke Medien, Rn. 56 und 64](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:62017CJ0469). Alle Ausnahmen gelten zudem nur, wenn sie die normale Verwertung nicht beeinträchtigen (Drei-Stufen-Test). Quelle: [Art. 5 Abs. 5 RL 2001/29/EG](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:32001L0029)

| Schranke | Was sie erlaubt | Passt sie für Songs2Anki? |
|---|---|---|
| **Privatkopie** § 53 UrhG | „einzelne Vervielfältigungen … durch eine natürliche Person zum privaten Gebrauch“, nicht für Erwerbszwecke, nicht von einer „offensichtlich rechtswidrig hergestellten oder öffentlich zugänglich gemachten Vorlage“. Kopien durch andere nur, „sofern dies unentgeltlich geschieht“. Die Kopien dürfen „weder verbreitet noch zu öffentlichen Wiedergaben benutzt werden“ (Abs. 6). [§ 53 UrhG](https://www.gesetze-im-internet.de/urhg/__53.html); [Art. 5 Abs. 2 lit. b RL 2001/29](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:32001L0029) | **Stufe a: ja.** Ab der Beta nicht für das, was *du* anderen zeigst. Offen bleibt, ob LRCLIB eine „offensichtlich rechtswidrige“ Vorlage ist: die Texte werden anonym hochgeladen und nicht lizenziert (siehe 2.5). Das ist gerichtlich nicht geklärt (**nicht verifiziert**). |
| **Vorübergehende Kopien** § 44a UrhG | Flüchtige oder begleitende Kopien als Teil eines technischen Verfahrens, um eine rechtmäßige Nutzung zu ermöglichen, „ohne eigenständige wirtschaftliche Bedeutung“. [§ 44a UrhG](https://www.gesetze-im-internet.de/urhg/__44a.html) | **Einschätzung:** Kann den Zwischenschritt beim Senden an Groq abdecken, wenn Groq nichts speichert (Zero Data Retention, siehe 3.7). Deckt nicht das dauerhafte Speichern in der App. |
| **Zitat** § 51 UrhG | Nutzung „zum Zweck des Zitats, sofern die Nutzung in ihrem Umfang durch den besonderen Zweck gerechtfertigt ist“. Nr. 2: „Stellen eines Werkes … in einem selbständigen Sprachwerk“. [§ 51 UrhG](https://www.gesetze-im-internet.de/urhg/__51.html) | **Eher nein**, siehe 1.5. |
| **Text und Data Mining** § 44b UrhG | Kopien für die „automatisierte Analyse … um daraus Informationen insbesondere über Muster, Trends und Korrelationen zu gewinnen“. Kopien sind zu löschen, wenn nicht mehr erforderlich. Gilt nur ohne maschinenlesbaren Nutzungsvorbehalt. [§ 44b UrhG](https://www.gesetze-im-internet.de/urhg/__44b.html); [Art. 4 RL (EU) 2019/790](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:32019L0790) | **Nein.** Übersetzen und Anzeigen ist keine Analyse nach Mustern. § 44b erlaubt nur Kopien für die Analyse, kein Anzeigen oder Zugänglichmachen (**Einschätzung** auf Basis des Wortlauts). |
| **Unterricht** § 60a UrhG | Nur „an Bildungseinrichtungen“ und nur „zu nicht kommerziellen Zwecken“, bis 15 % eines Werkes. [§ 60a UrhG](https://www.gesetze-im-internet.de/urhg/__60a.html) | **Nein.** Eine private Lern-App ist keine Bildungseinrichtung (Definition in Abs. 4). |

### 1.4 Die drei Stufen im Vergleich

**a) Privat, lokal auf deinem Mac (und dein iPhone im WLAN)**
- Speichern und Übersetzen für dich selbst ist durch die Privatkopie gedeckt (§ 53 Abs. 1). Die Übersetzung darfst du herstellen (§ 23 Abs. 1). Quellen: siehe oben.
- Restrisiko: die Frage „offensichtlich rechtswidrige Vorlage“ bei LRCLIB und YouTube Music (**nicht verifiziert**). Praktisch ist das Risiko sehr gering, solange nichts veröffentlicht wird (**Einschätzung**).
- Die README hält die Datenbank bereits aus Git heraus (`data/` in `.gitignore`). Das ist wichtig: ein öffentliches GitHub-Repo mit Liedtexten wäre eine öffentliche Zugänglichmachung.

**b) Geschlossene Beta mit ~100 eingeladenen Nutzern**
- Maßstab ist die **persönliche Beziehung** (§ 15 Abs. 3 UrhG). 100 Personen, die dich und einander größtenteils nicht persönlich kennen, sind nach deutschem Wortlaut Öffentlichkeit. „Nur auf Einladung“ allein ändert daran nichts (**Einschätzung**). Nach EuGH zählen auch alle, die nacheinander Zugang haben ([Reha Training, Rn. 44](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:62015CJ0117)).
- Ein **gemeinsamer Katalog** („einmal übersetzt, für alle genutzt“) macht Liedtexte und Übersetzungen öffentlich zugänglich (§ 19a, § 23). Das braucht die Zustimmung der Rechteinhaber. → 🔴
- **Pro-Nutzer-Speicherung** senkt das Risiko:
  - Der BGH hat entschieden: Wird eine einzelne Aufnahme jeweils **nur einer einzelnen Person** zugänglich gemacht, ist das keine öffentliche Zugänglichmachung, „selbst wenn diese einzelnen Personen in ihrer Gesamtheit eine Öffentlichkeit bilden“. Quelle: [BGH, Urt. v. 22.04.2009 – I ZR 216/06 „Internet-Videorecorder“, Leitsatz b](https://www.bundesgerichtshof.de/SharedDocs/Entscheidungen/DE/Zivilsenate/I_ZS/2006/I_ZR_216-06.pdf?__blob=publicationFile&v=1)
  - **Aber:** Der EuGH hat einen Cloud-Dienst, der selbst den Zugang zu den Werken liefert und dann für den Nutzer kopiert, **nicht** unter die Privatkopie fallen lassen. Er hat eine „Doppelfunktion“ (Vervielfältigung und Zurverfügungstellung) und braucht eine Erlaubnis. Quelle: [EuGH C‑265/16 VCAST, Rn. 37–39, 51–52 und Tenor](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:62016CJ0265)
  - → **Einschätzung:** Holt *dein Server* die Texte von LRCLIB und legt sie im Nutzerkonto ab, ähnelt das VCAST (🟡 bis 🔴). Holt oder fügt der **Nutzer selbst** den Text ein und speichert er ihn privat (am besten nur im eigenen Browser), bist du näher an der Privatkopie des Nutzers (🟡, eher gering).

**c) Öffentliche App**
- Ohne Lizenz sind vollständige Texte, Zeilen-Übersetzungen und ein gemeinsamer Katalog nicht zulässig (§§ 19a, 23 UrhG). → 🔴
- Rechtsfolgen: Unterlassung, bei Verschulden Schadensersatz, auch als „angemessene Vergütung“ (Lizenzanalogie). Quelle: [§ 97 UrhG](https://www.gesetze-im-internet.de/urhg/__97.html)

### 1.5 Ist eine einzelne Liedzeile auf einer Karteikarte ein Zitat?

**Voraussetzungen des Zitats (Primärquellen):**
1. **Zitatzweck mit Belegfunktion.** Der BGH: „Für den Zitatzweck ist es erforderlich, dass eine innere Verbindung zwischen den verwendeten fremden Werken oder Werkteilen und den eigenen Gedanken des Zitierenden hergestellt wird. Zitate sollen als Belegstelle oder Erörterungsgrundlage für selbständige Ausführungen des Zitierenden der Erleichterung der geistigen Auseinandersetzung dienen. Es genügt daher nicht, wenn die Verwendung des fremden Werkes nur zum Ziel hat, dieses dem Endnutzer leichter zugänglich zu machen oder sich selbst eigene Ausführungen zu ersparen.“ Quelle: [BGH, Urt. v. 30.11.2011 – I ZR 212/10 „Blühende Landschaften“, Rn. 12](https://www.bundesgerichtshof.de/SharedDocs/Entscheidungen/DE/Zivilsenate/I_ZS/2010/I_ZR_212-10.pdf?__blob=publicationFile&v=1)
2. **EuGH:** Ein Zitat dient dazu, „Aussagen zu erläutern, eine Meinung zu verteidigen oder eine geistige Auseinandersetzung zwischen dem Werk und den Aussagen des Nutzers zu ermöglichen“. Der Nutzer muss „eine direkte und enge Verknüpfung zwischen dem zitierten Werk und seinen eigenen Überlegungen herstellen“. Die Nutzung muss gegenüber den eigenen Aussagen „akzessorischer Natur“ sein. Quellen: [EuGH C‑516/17 Spiegel Online, Rn. 78–79](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:62017CJ0516); ebenso [EuGH C‑476/17 Pelham, Rn. 71](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:62017CJ0476) (der Nutzer muss „mit diesem Werk … interagieren“).
3. **Eigenes Werk?** Nach EuGH ist es „unerheblich, ob das Zitat in einem urheberrechtlich geschützten Werk oder aber in einem nicht urheberrechtlich geschützten Gegenstand erfolgt“ ([Spiegel Online, Rn. 78](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:62017CJ0516)). Die Zeile muss aber einer **eigenen Aussage** dienen. Der deutsche Wortlaut von § 51 S. 2 Nr. 2 nennt ein „selbständiges Sprachwerk“ ([§ 51 UrhG](https://www.gesetze-im-internet.de/urhg/__51.html)).
4. **Umfang:** nur so viel, wie der Zweck rechtfertigt ([§ 51 S. 1 UrhG](https://www.gesetze-im-internet.de/urhg/__51.html); [Art. 5 Abs. 3 lit. d RL 2001/29](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:32001L0029)).
5. **Quellenangabe** inklusive Urhebername (Textdichter), „es sei denn, dass dies nicht möglich ist“. Quelle: [§ 63 Abs. 1 und 2 UrhG](https://www.gesetze-im-internet.de/urhg/__63.html)

**Anwendung auf Songs2Anki (Einschätzung):**
- Eine Karte „Liedzeile + Übersetzung + Vokabel“ dient dazu, **den Text selbst zu lernen**. Das ist genau der Fall, den der BGH ausschließt: das Werk „dem Endnutzer leichter zugänglich zu machen“. Es gibt keine eigene Aussage *über* den Text, die die Zeile belegt.
- Karten zu **jeder** Zeile eines Songs ergeben zusammen den vollständigen Text. Das ist nicht mehr „akzessorisch“ und nicht mehr im Umfang gerechtfertigt.
- Etwas besser (aber weiter unsicher) wäre: wenige ausgewählte Zeilen pro Song, jeweils mit einer echten eigenen Erläuterung (Grammatik, Wortspiel, Bedeutung), mit Quellenangabe. Das bleibt 🟡.
- **Fazit:** Auf das Zitatrecht solltest du das Konzept nicht stützen.

### 1.6 Wie lizenzieren Lyrics-Dienste? Welche Rolle hat die GEMA?

- **GEMA:** Laut GEMA übertragen Mitglieder ihr u. a. Aufführungs-, Sende-, mechanische Vervielfältigungs- und „Making available rights i.e. make music available on the internet“. Quelle: [GEMA, „Which rights do I assign to GEMA …“](https://www.gema.de/en/w/help/creators/rights/deed-of-assignment/which-rights-do-i-assign-to-gema-with-the-deed-of-assignment)
  - Ob die GEMA auch die **reine Textanzeige** (Liedtext ohne Musik) lizenziert, steht dort nicht. → **nicht verifiziert**
  - Für **Übersetzungen** und **Abdruckrechte** verweist die GEMA auf Urheber und Verlage: „Bei verlegten Werken wird in aller Regel der Original- bzw. deutsche Subverleger der Ansprechpartner sein“. Ein Abdruckverleger braucht die Autorisierung vom Original- oder Subverleger. Quelle: [GEMA, Information „Schutzfähige Bearbeitungen“, S. 2](https://www.gema.de/fileadmin/user_upload/Musikurheber/Informationen/information_schutzfaehige_bearbeitungen.pdf)
  - Rechteinhaber pro Werk findest du über die GEMA-Werksuche (in derselben Quelle genannt): <https://online.gema.de/werke/>
  - → **Einschätzung:** Für Lyrics-Anzeige und Übersetzungen sind die **Musikverlage** die richtigen Ansprechpartner, nicht die GEMA.
- **Musixmatch / LyricFind:** Die offiziellen Seiten (musixmatch.com, developer.musixmatch.com, lyricfind.com) haben für mein Recherche-Werkzeug den Zugriff gesperrt. Ihre Lizenzbedingungen (z. B. Anteil der Texte im Gratis-Tarif, Cache-Regeln, Übersetzungsrechte) sind daher **nicht verifiziert**. Bitte selbst prüfen: <https://developer.musixmatch.com>, <https://www.lyricfind.com>.
- **Beleg, dass Lyrics lizenziert sind (eigene Prüfung):** Ein Abruf der YouTube-Music-Lyrics mit Zeitstempeln über `ytmusicapi` am 29.09.2026 lieferte das Feld `source: "Source: Musixmatch"`. YouTube Music zeigt also von Musixmatch lizenzierte Texte. Diese Lizenz gilt für YouTube, nicht für Songs2Anki. (Primärbeobachtung: API-Antwort, Track „La solitudine“, Lyrics-ID `MPLYt_dDdMKzXmIDl-11`.)

---

## 2. Nutzungsbedingungen der Dienste

### 2.1 Spotify

**Bedingungen (Spotify Developer Terms, Version 10, gültig ab 15. Mai 2025)** – Quelle: <https://developer.spotify.com/terms>
- „Spotify Content“ umfasst ausdrücklich auch „song lyrics, metadata, playlists“ (Abschnitt Definitionen).
- **Speichern:** „you may not store, aggregate or create compilations or databases of Spotify Content, other than as strictly necessary to operate your SDA“ und „Do not store Spotify Content indefinitely.“ (Section IV, „Storing Spotify Content“)
- **Cachen:** nur „temporary caching of: metadata and cover art“, soweit für die Performance nötig (Section IV, „Local caching“).
- **Scraping verboten:** „using any robot, spider, site search/retrieval application, or other tool to retrieve, duplicate, or index any portion of the Spotify Service or Spotify Content (which includes playlist data)“ (Section IV, „Improper use“). Das „Spotify Service“ umfasst auch die „websites“ (Definitionen). → **Scraping von `open.spotify.com`/Embed-Seiten ist verboten.** Embeds selbst: „By using Spotify Embeds, you accept the Spotify Developer Terms of Service.“ Quelle: <https://developer.spotify.com/documentation/embeds>
- **KI:** Verboten ist, Spotify Content „to train a machine learning or AI model or otherwise ingesting Spotify Content into a machine learning or AI model“ (Section IV, „General restrictions“). → **Einschätzung:** Schicke keine Spotify-Metadaten (Titel/Artist aus Spotify) im Prompt an Groq. Schicke nur die Liedzeilen aus anderer Quelle.
- **Spotify-Nutzerrichtlinien** (gültig ab 06.06.2022) verbieten zusätzlich „‚Crawling‘ oder ‚Scraping‘, ob manuell oder automatisiert, oder Nutzung anderweitiger automatisierter Verfahren (insbesondere Bots, Scrapers und Spiders)“. Quelle: <https://www.spotify.com/de/legal/user-guidelines/>

**Developer Policy** – Quelle: <https://developer.spotify.com/policy>
- Metadaten müssen mit einem **Link zurück zu Spotify** angezeigt werden. Metadaten dürfen nicht als eigenständiger Dienst angeboten werden (Abschnitt II).
- Übertragung von Daten an einen anderen Dienst ist verboten, außer um die persönlichen Daten des Nutzers oder „the metadata of the user's playlists“ zu übertragen (Abschnitt III). → Playlist-Import der **eigenen** Playlists eines Nutzers ist damit vereinbar (**Einschätzung**).
- Keine Produkte, die sich an Kinder richten (Abschnitt III).

**Zugang für neue Apps (entscheidend):**
- **Seit 27.11.2024** können neue Apps bzw. Apps im Development Mode u. a. Related Artists, Recommendations, Audio Features, Audio Analysis, Featured und Category Playlists, 30‑Sekunden-Previews sowie „algorithmic and Spotify-owned editorial playlists“ nicht mehr nutzen. Quelle: [Spotify-Blog, 27.11.2024](https://developer.spotify.com/blog/2024-11-27-changes-to-the-web-api)
- **Seit 15.05.2025 gilt für Extended Quota Mode:** nur für Organisationen, nicht für Einzelpersonen. Voraussetzungen u. a. „legally registered business“, „active, and Launched Service“ und „at least 250k MAUs“. Quellen: [Quota modes](https://developer.spotify.com/documentation/web-api/concepts/quota-modes); [Blog 15.04.2025](https://developer.spotify.com/blog/2025-04-15-updating-the-criteria-for-web-api-extended-access)
- **Development Mode seit 11.02.2026** (für neue Client-IDs; für bestehende seit 09.03.2026): Premium des App-Owners nötig, **höchstens 5 autorisierte Nutzer** pro Client-ID, weniger Endpunkte. Quelle: [Blog 06.02.2026](https://developer.spotify.com/blog/2026-02-06-update-on-developer-access-and-platform-security). Update laut Blog: Die Endpunkt-Einschränkungen für **bestehende** Integrationen wurden verschoben. Premium-Pflicht, Nutzerlimit und Client-ID-Limit gelten aber.
- **Für neue Dev-Mode-Apps** laut Migration Guide:
  - Playlist-Inhalte gibt es nur noch für Playlists, die der Nutzer **besitzt oder mitbearbeitet** („Playlist contents are only returned for playlists the user owns or collaborates on“).
  - Das Feld **`external_ids` (enthält die ISRC)** wird aus Track-Objekten entfernt.
  - `GET /users/{id}/playlists` fällt weg, und die Suche liefert maximal 10 Treffer.
  - Quelle: [February 2026 Migration Guide](https://developer.spotify.com/documentation/web-api/tutorials/february-2026-migration-guide). Auch die Referenz sagt zu `GET /playlists/{id}/items`: „only accessible for playlists owned by the current user or playlists the user is a collaborator of“ ([Referenz](https://developer.spotify.com/documentation/web-api/reference/get-playlists-items)).
- **Seit 23.07.2026:** bis zu 25 Client-IDs pro Entwicklerkonto, die Quote wird aber **pro Konto** geteilt. Quelle: [Blog 23.07.2026](https://developer.spotify.com/blog/2026-07-23-web-api-quota-updates). Das Nutzerlimit von 5 pro App bleibt laut [Quota modes](https://developer.spotify.com/documentation/web-api/concepts/quota-modes).

**Fazit Spotify:** Für dich allein geht es (mit Premium, nur eigene Playlists, ISRC über MusicBrainz nachschlagen). Für ~100 Nutzer geht es **nicht** regelkonform.

### 2.2 Apple (Apple Music API / MusicKit und iTunes Search API)

**MusicKit / Apple Music API** – Apple Developer Program License Agreement, Abschnitt **3.3.6 D. „MusicKit“** – Quelle: <https://developer.apple.com/support/terms/apple-developer-program-license-agreement/>
- „You agree not to call the MusicKit APIs … for purposes unrelated to facilitating access to Your end users’ Apple Music subscriptions.“
- „album art and music-related text from the MusicKit API may not be used separately from music playback or managing playlists“.
- „Metadata from users (such as playlists and favorites) may be used only to provide a service or function that is clearly disclosed to end users and that is directly relevant to the use of Your Application“.
- Keine Monetarisierung des Zugangs zu Apple Music.
- Technisch liefert die API eine ISRC (`isrc` in `Songs.Attributes`). Quelle: [Apple Music API – Songs.Attributes](https://developer.apple.com/documentation/applemusicapi/songs/attributes-data.dictionary)
- → **Einschätzung:** Einen Apple-Music-Playlist-Import für Karteikarten *ohne* Wiedergabe deckt der Zweck „Zugang zum Apple-Music-Abo“ nur schwer. Das ist 🟡 (klar offenlegen, eng halten) und öffentlich 🔴.

**iTunes Search API** – Quelle: <https://performance-partners.apple.com/search-api>
- Lookups sind vorgesehen: „You can also call an ID-based lookup request to create mappings between your content library and the digital catalog.“
- **Promo-Inhalte** (Previews, Cover) nur „to promote store content and not for entertainment purposes“. Zudem nicht „downloaded, saved, cached“ und nicht „for independent entertainment value“ (Abschnitt „Legal“).
- Limit: „approximately 20 calls per minute“. Große Websites sollen Caching nutzen.
- Die Antwort enthält **keine ISRC** (eigene Prüfung: `itunes.apple.com/lookup` liefert Titel, Artist, Album, aber kein ISRC-Feld).
- → **Einschätzung:** Titel und Artist aus einem Apple-Music-Link auflösen ist vertretbar (🟢/🟡). Cover und Previews nicht zweckfremd nutzen.

### 2.3 YouTube / YouTube Music

**YouTube-Nutzungsbedingungen** (deutsche Fassung, „Erlaubnisse und Einschränkungen“, Datum laut Seite 5. Januar 2022) – Quelle: <https://www.youtube.com/t/terms>
- Verboten: „Mit automatisierten Verfahren (z. B. Robotern, Botnets oder Scrapern) auf den Dienst zuzugreifen“. Ausgenommen sind nur (a) öffentliche Suchmaschinen nach robots.txt, (b) Zugriffe „nach vorheriger Genehmigung durch YouTube in Textform“ und (c) Zugriffe, „soweit durch anwendbares Recht gestattet“. Keine gesetzliche Erlaubnis passt hier (TDM nach § 44b deckt Anzeigen und Übersetzen nicht, siehe 1.3; **Einschätzung**).
- Verboten: Teile des Dienstes oder Inhalte „zu vervielfältigen, herunterzuladen, zu verbreiten“ ohne Erlaubnis.
- → `yt-dlp` (aktuell für Playlist-Titel genutzt, siehe README) und `ytmusicapi` greifen automatisiert zu. Das ist ein **Vertragsverstoß**. Er ist privat kaum relevant, gehostet aber ein echtes Risiko (Sperren, Abmahnung möglich) (**Einschätzung**).

**YouTube API Services – Developer Policies** (zuletzt aktualisiert 14.09.2026) – Quelle: <https://developers.google.com/youtube/terms/developer-policies>
- **Scraping:** „You and your API Clients must not … directly or indirectly, scrape YouTube Applications … or obtain scraped YouTube data or content.“ (Abschnitt III.E, „Scraping“)
- **Keine inoffiziellen APIs:** „You must not use undocumented APIs without express permission.“ (Abschnitt „Undocumented Services“). Außerdem verboten: „use any technology other than YouTube API Services to access or retrieve API Data“.
- **Speicherdauer (III.E.4):**
  - Nicht autorisierte API-Daten nur „temporarily … but not longer than 30 calendar days“.
  - Autorisierte Daten „for no longer than 30 calendar days“, danach „either delete or refresh“.
- **`ytmusicapi`** beschreibt sich selbst so: es „emulates YouTube Music web client requests using the user's cookie data for authentication“ und ist inoffiziell. Quelle: <https://github.com/sigma67/ytmusicapi>. → Das ist eine „undocumented API“.
- → **Legaler Weg:** YouTube Data API v3 (offiziell) nur zum Einlesen der Playlist. Dann den Song über MusicBrainz identifizieren und nur die MusicBrainz-Daten dauerhaft speichern. YouTube-Daten nach spätestens 30 Tagen löschen oder aktualisieren. Die YouTube API liefert keine ISRC (**Einschätzung**, nicht separat geprüft).

### 2.4 Deezer

**Deezer API Terms of Use** – Quelle: <https://developers.deezer.com/termsofuse>
- **IV. Non-commercial use:** „strictly limited for a non-commercial purpose“. Der Entwickler darf „directly or indirectly, any moneys, incomes, revenues, data or any other consideration“ nicht erzielen. Und: „The use of the Content is limited to a strictly private use within a family scope.“
- **XI:** französisches Recht.
- Deezer-FAQ: „There is no paid API“, Whitelisting nur mit kommerzieller Vereinbarung. Quelle: [Deezer FAQs For Developers (14.05.2025)](https://support.deezer.com/hc/en-gb/articles/360011538897-Deezer-FAQs-For-Developers)
- Technisch liefert die öffentliche API eine ISRC (eigene Prüfung: `api.deezer.com/track/isrc:USUM71703861` gibt ein `isrc`-Feld zurück).
- **Neue Apps anlegen:** Laut Sekundärquellen (GitHub-Issues) zeigt das Portal „We're not accepting new application creation at this time.“ Das ist **nicht verifiziert** (die Portalseite ist nur eingeloggt sichtbar).
- → Privat 🟢. Beta mit Fremden 🟡 (verträgt sich schlecht mit „family scope“). Öffentlich oder kommerziell 🔴.

### 2.5 LRCLIB

Quelle: API-Doku <https://lrclib.net/docs> (Text aus dem offiziellen Frontend-Bundle von lrclib.net gelesen, weil die Seite per JavaScript rendert)
- „openly accessible to all users and applications. There is no need for an API key or any kind of registering!“
- Pflicht: eigener **User-Agent** mit App-Name, Version und Link/E-Mail. Bei `429` den `Retry-After`-Header beachten, sonst droht eine temporäre Sperre. Empfohlen sind 200–500 ms Pause zwischen Anfragen.
- **Texte kommen anonym:** „Publish a new lyrics … This API can be called anonymously, and no registration is required.“
- Es gibt eine Meldefunktion u. a. für „a copyright violation“ (`POST /api/flag`).
- **Lizenz:** Der Server-Code steht unter MIT ([GitHub](https://github.com/tranxuanthang/lrclib)). Die CC0-Widmung auf der Seite gilt nur für die „Lyricsfile specification and documentation“, **nicht für die Liedtexte**. Für die Texte nennt LRCLIB weder Lizenz noch Nutzungsbedingungen.
- → **Einschätzung:** LRCLIB kann keine Rechte an Liedtexten einräumen, die ihm selbst nicht gehören. Die API-Nutzung ist erlaubt, die Texte bleiben aber urheberrechtlich geschützt (siehe Kapitel 1).

### 2.6 MusicBrainz (Empfehlung für Metadaten)

- „The core data of the database is licensed under the CC0, which is effectively placing the data into the Public Domain.“ Quelle: [MusicBrainz Data License](https://musicbrainz.org/doc/About/Data_License)
- Zu den Kerndaten gehören u. a. „Artists … Recordings, Release Groups, Releases … Works“. Quelle: [MusicBrainz Database](https://musicbrainz.org/doc/MusicBrainz_Database). ISRCs hängen in MusicBrainz an Recordings. Dass sie damit ausdrücklich zu den CC0-Kerndaten zählen, steht dort nicht wörtlich (**Einschätzung**: sehr wahrscheinlich).
- API-Regeln: aussagekräftiger User-Agent mit Kontakt. Pro IP „(on average) 1 request per second“. Quelle: [Rate Limiting](https://musicbrainz.org/doc/MusicBrainz_API/Rate_Limiting)

### 2.7 Übersicht: Titel, Artist, ISRC – was ist erlaubt?

**Gesetzlich:** Einzelne Fakten wie Titel, Künstlername oder ISRC sind in der Regel keine geschützten Werke (vgl. [EuGH Infopaq, Rn. 46](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:62008CJ0005); **Einschätzung**: sehr originelle Titel sind eine seltene Ausnahme). Eine Datenbank als Ganzes kann aber geschützt sein. Verboten ist dann, „einen nach Art oder Umfang wesentlichen Teil“ zu übernehmen oder unwesentliche Teile „wiederholt und systematisch“ zu entnehmen. Quelle: [§ 87b Abs. 1 UrhG](https://www.gesetze-im-internet.de/urhg/__87b.html). **Vertraglich** gelten zusätzlich die API-Bedingungen:

| Quelle | ISRC verfügbar? | Speichern erlaubt? | Nutzung ab Beta |
|---|---|---|---|
| Spotify Web API | Nicht mehr für neue Dev-Mode-Apps | Nur „strictly necessary“, nicht unbegrenzt, mit Link zu Spotify | 🔴 (5-Nutzer-Limit) |
| Apple Music API | Ja (`isrc`) | Nur im Rahmen von Wiedergabe/Playlist-Verwaltung | 🟡 |
| iTunes Search API | Nein | Caching empfohlen. Promo-Inhalte nicht speichern | 🟡 |
| YouTube Data API | Nein (**Einschätzung**) | Max. 30 Tage, dann löschen oder aktualisieren | 🟡 |
| YouTube per yt-dlp/ytmusicapi | – | – (Zugriff selbst verboten) | 🔴 |
| Deezer API | Ja | Keine konkrete Regel, aber nur privat/Familie, nicht kommerziell | 🟡/🔴 |
| MusicBrainz | Ja (an Recordings) | Ja, Kerndaten CC0 | 🟢 |

---

## 3. Datenschutz (DSGVO) und Anbieterkennzeichnung (DDG/MStV)

### 3.1 Wann gilt die DSGVO überhaupt?

- Die DSGVO gilt nicht für Verarbeitung „durch natürliche Personen zur Ausübung ausschließlich persönlicher oder familiärer Tätigkeiten“, also „ohne Bezug zu einer beruflichen oder wirtschaftlichen Tätigkeit“. Quellen: [Art. 2 Abs. 2 lit. c DSGVO und Erwägungsgrund 18](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:32016R0679)
- Der EuGH legt diese Ausnahme eng aus: Sie gilt nur für „Tätigkeiten …, die zum Privat- oder Familienleben von Einzelpersonen gehören“, nicht bei Veröffentlichung im Internet für „eine unbegrenzte Zahl von Personen“. Quelle: [EuGH C‑101/01 Lindqvist, Rn. 47](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:62001CJ0101) (noch zur alten Richtlinie 95/46, gleiche Ausnahme)
- → **Stufe a:** DSGVO gilt nicht. **Stufe b und c:** Du verarbeitest Konten, E-Mails, Lernstand und IP-Adressen fremder Menschen, also gilt die DSGVO voll (**Einschätzung**).

### 3.2 Impressum

- **§ 5 DDG** gilt für „geschäftsmäßige, in der Regel gegen Entgelt angebotene digitale Dienste“. Pflichtangaben: Name, Anschrift, E-Mail, bei Firmen Register und USt-ID usw. Sie müssen „leicht erkennbar, unmittelbar erreichbar und ständig verfügbar“ sein. Quelle: [§ 5 DDG](https://www.gesetze-im-internet.de/ddg/__5.html)
- **§ 18 Abs. 1 MStV** gilt schon für Telemedien, „die nicht ausschließlich persönlichen oder familiären Zwecken dienen“. Pflichtangaben: „Name und Anschrift“. Quelle: [§ 18 MStV (Bayern.Recht)](https://www.gesetze-bayern.de/Content/Document/MStV-18)
- → **Stufe a:** kein Impressum. **Stufe b (kostenlos):** mindestens Name und ladungsfähige Anschrift nach MStV. Ob § 5 DDG bei einer kostenlosen Beta greift, ist unsicher. Ein vollständiges Impressum schadet nicht (**Einschätzung**). **Stufe c:** vollständiges Impressum nach § 5 DDG.

### 3.3 Datenschutzerklärung (Art. 13 DSGVO)

Wenn du Daten bei Nutzern erhebst, musst du „zum Zeitpunkt der Erhebung“ informieren. Quelle: [Art. 13 DSGVO](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:32016R0679)
- **Abs. 1:** Name und Kontakt des Verantwortlichen, Zwecke und **Rechtsgrundlage**, ggf. berechtigte Interessen, **Empfänger** (z. B. Hoster, Supabase, ggf. Groq) und die Absicht einer **Drittlandübermittlung** mit Angabe von Angemessenheitsbeschluss oder Garantien (z. B. SCC).
- **Abs. 2:** Speicherdauer, Betroffenenrechte usw.

### 3.4 Rechtsgrundlage, Verzeichnis, Cookies

- **Rechtsgrundlage:** Für Konto und Lernfunktion passt Art. 6 Abs. 1 lit. b DSGVO (Vertragserfüllung), für Sicherheits-Logs lit. f (berechtigtes Interesse). Quelle: [Art. 6 Abs. 1 DSGVO](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:32016R0679)
- **Verzeichnis von Verarbeitungstätigkeiten (Art. 30):** Die Ausnahme für unter 250 Mitarbeiter gilt nicht, wenn die Verarbeitung „nicht nur gelegentlich erfolgt“. Eine laufende Web-App verarbeitet dauernd, also brauchst du ein kurzes Verzeichnis. Quelle: [Art. 30 Abs. 5 DSGVO](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:32016R0679)
- **Cookies/LocalStorage:** Ohne Einwilligung nur, wenn „unbedingt erforderlich“ für den vom Nutzer gewünschten Dienst, z. B. ein Login-Cookie. Quelle: [§ 25 Abs. 2 Nr. 2 TDDDG](https://www.gesetze-im-internet.de/ttdsg/__25.html). → Ohne Tracking/Analytics brauchst du **keinen Cookie-Banner** (**Einschätzung**).

### 3.5 Auftragsverarbeitung (Art. 28 DSGVO): Hosting, Supabase, Groq

- Du darfst nur Auftragsverarbeiter nutzen, die „hinreichend Garantien“ bieten. Grundlage ist ein Vertrag (Abs. 1, 3), und der darf elektronisch sein (Abs. 9). Quelle: [Art. 28 DSGVO](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:32016R0679)
- **Supabase:**
  - Das DPA (Version 1 vom 01.08.2026) ist Teil der Supabase-AGB. Vertragspartner ist **Supabase Pte. Ltd.** (Singapur).
  - SCC gelten automatisch: „acceptance of the Agreement shall have the same effect as signing the SCCs“.
  - Wählt der Kunde eine Region, werden die Daten dort „stored and primarily Processed“.
  - Quelle: <https://supabase.com/legal/dpa>
  - EU-Regionen gibt es u. a. in **Frankfurt (`eu-central-1`)**, Irland, Paris, Stockholm und Zürich. Quelle: <https://supabase.com/docs/guides/platform/regions>
  - Datenschutzhinweis: Übermittlungen in die USA und nach Singapur laufen über SCC, und Supabase handelt für Kundendaten „primarily as a processor“. Quelle: <https://supabase.com/privacy>
- **Groq:**
  - Das DPA (gültig ab 15.10.2025) ist Teil des Services Agreement. Groq ist Processor.
  - Es gelten EU-SCC **Modul 2** (Controller → Processor) und **Modul 3**, nach irischem Recht. Mit Annahme des Agreements gelten sie als unterschrieben.
  - Quelle: <https://console.groq.com/docs/legal/customer-data-processing-addendum>
  - Vertragspartner für Kunden im EWR ist laut Services Agreement (zuletzt geändert 22.06.2026) „**Groq UK Limited**“. Quelle: <https://console.groq.com/docs/legal/services-agreement>
- **Webhoster** (falls nicht Supabase): Mit jedem Hoster, der Nutzerdaten verarbeitet, brauchst du ein AVV. Am einfachsten ist ein Anbieter mit Sitz und Rechenzentrum in der EU (**Einschätzung**).

### 3.6 Übermittlung in Drittländer (Art. 44 ff. DSGVO) – DPF-Prüfung

- Jede Übermittlung in ein Drittland muss die Bedingungen von Kapitel V erfüllen ([Art. 44](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:32016R0679)). Möglich ist sie entweder per Angemessenheitsbeschluss (Art. 45) oder mit „geeigneten Garantien“ wie Standarddatenschutzklauseln (Art. 46 Abs. 2 lit. c).
- **EU-US Data Privacy Framework:** Angemessen ist der Schutz nur für Organisationen, die in der „Data Privacy Framework List“ **aufgeführt sind**. Quelle: [Durchführungsbeschluss (EU) 2023/1795, Art. 1](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:32023D1795)
- **Prüfung der offiziellen DPF-Liste am 29.09.2026:** Ich habe die Suche von <https://www.dataprivacyframework.gov/list> genutzt (dieselbe Datenquelle, die die Seite verwendet). Gesucht habe ich unter aktiven **und** inaktiven Teilnehmern nach „Groq“, „Groq, Inc“, „Groq Inc“, „GroqCloud“, „Supabase“ und „Supabase, Inc“. Zusätzlich habe ich alle Einträge mit „G“ (134 aktiv, 145 inaktiv) und „S“ (359 aktiv, 383 inaktiv) durchgesehen.
  - **Ergebnis: Weder Groq noch Supabase ist gelistet.**
  - Gegenprobe, dass die Suche funktioniert: Google LLC, Vercel Inc., Cloudflare, Inc. und Fly.io wurden gefunden.
- **Folge:** Übermittlungen an nicht zertifizierte US-Empfänger „können nicht auf den Angemessenheitsbeschluss … gestützt werden“. Stattdessen braucht es z. B. SCC. Quelle: [DSK, Anwendungshinweise EU-US DPF vom 04.09.2023, Abschnitt IV.1, S. 30](https://datenschutzkonferenz-online.de/media/ah/230904_DSK_Ah_EU_US.pdf). Ebenso der EDSA: Übermittlungen an nicht gelistete Stellen „cannot be based on the Adequacy Decision“. Quelle: [EDPB Information note, Nr. 2](https://www.edpb.europa.eu/system/files/2023-07/edpb_informationnoteadequacydecisionus_en.pdf)
- **Transfer Impact Assessment (TIA):** Bei SCC ist eine Bewertung der Rechtslage im Drittland nötig. Die US-Schutzmaßnahmen im Bereich nationale Sicherheit gelten aber „unabhängig von den verwendeten Übermittlungsinstrumenten“. Du darfst deshalb die Bewertung der Kommission für dein TIA berücksichtigen. Quellen: [DSK, Abschnitt IV.2, S. 30–31](https://datenschutzkonferenz-online.de/media/ah/230904_DSK_Ah_EU_US.pdf); [EDPB Information note, Nr. 2](https://www.edpb.europa.eu/system/files/2023-07/edpb_informationnoteadequacydecisionus_en.pdf)
- **Gerichtsstand des DPF:**
  - Das EuG hat die Klage gegen den DPF-Beschluss **abgewiesen** ([EuG, Urt. v. 03.09.2025, T‑553/23 Latombe/Kommission](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:62023TJ0553)).
  - Dagegen läuft ein **Rechtsmittel beim EuGH (C‑703/25 P)**, eingelegt am 31.10.2025 ([ABl. C/2025/6610](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:62025CN0703)).
  - Ein Urteil oder Schlussanträge habe ich am 29.09.2026 in EUR-Lex nicht gefunden.
  - Die DSK rät, sich auf eine mögliche Ungültigerklärung einzustellen ([DSK, Abschnitt V, S. 31](https://datenschutzkonferenz-online.de/media/ah/230904_DSK_Ah_EU_US.pdf)). Für Groq und Supabase ist das ohnehin egal, weil beide über SCC laufen.
- **Hinweis:** Auch bei Speicherung in Frankfurt kann eine „faktische Zugriffsmöglichkeit“ aus dem Drittland (z. B. Support) eine Übermittlung sein. Quelle: [DSK, Abschnitt I.1.1, S. 4](https://datenschutzkonferenz-online.de/media/ah/230904_DSK_Ah_EU_US.pdf). Deshalb gehören die SCC im Supabase-DPA trotzdem dazu.

### 3.7 Was gilt, wenn nur Liedtexte an Groq gehen?

- **DSGVO:** Personenbezogene Daten sind Informationen über „eine identifizierte oder identifizierbare natürliche Person“ ([Art. 4 Nr. 1 DSGVO](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:32016R0679)). Für „anonyme Informationen“ gelten die Datenschutzgrundsätze nicht ([Erwägungsgrund 26](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:32016R0679)). Ein Liedtext ohne Nutzerbezug ist kein personenbezogenes Datum.
  - Dann brauchst du für Groq **kein AVV und keine Drittland-Grundlage** (**Einschätzung**). Voraussetzung: Die Anfrage kommt von deinem Server (nicht vom Browser des Nutzers, sonst sieht Groq dessen IP-Adresse), und im Prompt stehen **keine** Nutzer-IDs, E-Mails, Notizen oder Freitexte der Nutzer.
  - Vorsicht: Auch die Kombination „Nutzer X lernt Song Y“ ist personenbezogen. Deshalb Übersetzungen nur für die Zeile anfragen, ohne Kontext zum Nutzer (**Einschätzung**).
- **Groq-Datenpraxis** (Quelle: [Your Data in GroqCloud](https://console.groq.com/docs/your-data)):
  - „By default, Groq does not retain customer data for inference requests.“
  - Ausnahmen: Batch und Fine-Tuning. Außerdem Logs bei Fehlersuche oder Missbrauchsverdacht, „retained for up to 30 days“.
  - Mit **Zero Data Retention (ZDR)** „Groq will not retain customer data for system reliability and abuse monitoring“.
  - Speicherort: „Google Cloud Platform (GCP) buckets located in the United States“.
- **Training:** „Groq is not permitted to use Inputs or Outputs for training or fine-tuning any AI Model Services or other models, unless explicitly granted permission or instructed by Customer.“ Quelle: [Groq Services Agreement, Abschnitt 4.2](https://console.groq.com/docs/legal/services-agreement)
- **Wichtig für das Urheberrecht:** Im selben Abschnitt 4.2 versicherst du: „Customer represents and warrants that it and its Authorized Users have all rights, licenses, and permissions required to submit Inputs“. Außerdem: „Cloud Services … are not for consumer use.“ → Wer fremde, unlizenzierte Liedtexte massenhaft sendet, verletzt ggf. diese Zusicherung. Privat ist das Risiko gering, bei einem öffentlichen Katalog relevant (**Einschätzung**).
- Die Groq-Datenschutzerklärung (gültig ab 12.11.2025, Groq LLC) gilt ausdrücklich **nicht** für Kundendaten der Cloud-Dienste. Dafür gelten Services Agreement und DPA. Quelle: <https://groq.com/privacy-policy>

### 3.8 Wenn Nutzer selbst Texte einfügen (Hosting)

Wenn Nutzer Texte einfügen, die **andere sehen können**, bist du Hosting-Anbieter:
- Du haftest nicht, solange du keine Kenntnis hast und nach Kenntnis „zügig“ sperrst ([Art. 6 DSA](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:32022R2065)).
- Du musst ein leicht zugängliches elektronisches **Meldeverfahren** anbieten ([Art. 16 DSA](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:32022R2065)).

Das gilt nicht für Texte, die *deine App selbst* von LRCLIB holt und anzeigt. Die sind dein eigenes Angebot (**Einschätzung**).

---

## 4. Handlungsempfehlungen

### Stufe a – privat, lokal (jetzt)

1. **So lassen, wie es ist:** Datenbank nur lokal, `data/` bleibt in `.gitignore`. Keine Liedtexte in Tests, Fixtures oder Screenshots im (ggf. öffentlichen) Repo.
2. **Übersetzung lokal mit Ollama** (wie in der README) ist rechtlich die sauberste Variante: keine Übermittlung, kein AVV, keine Groq-Zusicherung. Falls du doch Groq nutzt:
   - **ZDR einschalten** (Data Controls), dann ist § 44a eher erfüllt.
   - Nur Liedzeilen senden, keine Spotify-Metadaten im Prompt (Spotify-KI-Verbot).
3. **LRCLIB korrekt nutzen:** eigener User-Agent (`Songs2Anki/<version> (<Projektlink oder Kontakt>)`), `Retry-After` beachten, 200–500 ms Pause.
4. **YouTube:** `yt-dlp` und `ytmusicapi` verstoßen gegen die YouTube-Bedingungen. Privat ist das Risiko gering. Besser ist schon jetzt die **YouTube Data API v3** für Playlists, weil du das für Stufe b ohnehin brauchst. Die `ytmusicapi`-Lyrics höchstens als manuellen Notnagel nutzen.
5. **Spotify (optional):** eine eigene Dev-Mode-App (Premium nötig). Neue Apps bekommen nur eigene oder kollaborative Playlists und **keine ISRC**, also die ISRC über **MusicBrainz** nachschlagen.
6. **Quelle speichern:** pro Song `lyrics_source` (gibt es schon) und die Textdichter aus MusicBrainz. Das brauchst du später für Quellenangaben (§ 63) und Lizenzanfragen.

### Stufe b – geschlossene Beta (~100 eingeladene Nutzer)

**Architektur-Änderung „Lyrics bleiben beim Nutzer“ (größter Hebel):**
1. **Kein gemeinsamer Lyrics- oder Übersetzungs-Katalog.** Vollständige Texte und Zeilen-Übersetzungen nur **pro Nutzer** speichern und nie anderen zeigen.
2. **Der Nutzer holt den Text selbst:** Der Browser des Nutzers ruft LRCLIB direkt ab (Header `X-User-Agent` bzw. `Lrclib-Client` sind laut Doku für Browser vorgesehen). Alternativ fügt der Nutzer den Text ein. Gespeichert wird **lokal im Browser** (IndexedDB) oder verschlüsselt im Nutzerkonto. So verhinderst du, dass *dein Server* Texte beschafft und verteilt (VCAST-Risiko).
3. **Geteilt werden nur ungeschützte Daten:**
   - ein **Wörterbuch** (Wort/Grundform → Bedeutung, Wortart); einzelne Wörter sind nicht geschützt (Infopaq Rn. 46)
   - Song-Metadaten aus **MusicBrainz** (CC0)
   - Zeilen-**Positionen oder Hashes** statt Zeilentext
   
   So bleibt „einmal übersetzt, für alle genutzt“ für die Wortebene erhalten.
4. **Zeilen-Übersetzungen** nur für den Nutzer erzeugen und nicht in einen gemeinsamen Cache legen. Oder bei Bedarf neu erzeugen: Das kostet mehr Tokens, ist aber rechtlich sauberer.
5. **Karten:** Die Liedzeile kommt aus der privaten Kopie des Nutzers. Für den Volltext besser auf offizielle Anbieter verlinken (Spotify, Apple Music, YouTube Music zeigen lizenzierte Lyrics) statt ihn selbst anzuzeigen.
6. **Gruppe klein und persönlich halten** (Freunde, Familie, Kurs), wenn du für eine Übergangszeit doch Texte teilen willst. Je enger die persönliche Beziehung, desto eher „nicht öffentlich“ (§ 15 Abs. 3). Bei 100 Personen trägt das aber kaum (**Einschätzung**).

**Musikdienste:**

7. **Spotify:** Mit 5 Nutzern pro App ist es für die Beta nicht nutzbar. Stattdessen: Import über **YouTube Data API**, **Apple Music** (nur mit klarer Offenlegung, 🟡), manuelle Eingabe „Artist – Titel“ und Suche über **MusicBrainz**.
8. **YouTube:** nur die offizielle Data API. YouTube-Daten nach spätestens 30 Tagen löschen oder aktualisieren, dauerhaft nur MusicBrainz-IDs speichern.
9. **Deezer:** nicht für die Beta einplanen (Klausel „family scope“, Portal für neue Apps wohl geschlossen).

**Pflichten:**

10. **Impressum** mit Name und ladungsfähiger Anschrift (§ 18 MStV), besser gleich vollständig nach § 5 DDG, plus E-Mail.
11. **Datenschutzerklärung** nach Art. 13: Hoster/Supabase als Empfänger, SCC-Hinweis (Singapur/USA), Speicherdauer, Rechte. Groq nur nennen, wenn doch personenbezogene Daten dorthin gehen.
12. **AVV:** Supabase-DPA und SCC gelten mit der Annahme der AGB. Als PDF ablegen und eine **EU-Region (Frankfurt)** wählen. Ein **kurzes TIA** schreiben und dabei auf die DSK-Aussage verweisen (US-Schutzmaßnahmen gelten unabhängig vom Instrument).
13. **Verzeichnis der Verarbeitungstätigkeiten** (1–2 Seiten reichen) und Basis-Sicherheit (Art. 32): TLS, Row Level Security in Supabase, Passwort-Hashing über Supabase Auth.
14. **Kein Tracking** → kein Cookie-Banner nötig (§ 25 Abs. 2 Nr. 2 TDDDG).
15. **Beta-Nutzungsbedingungen:** Nutzer bestätigen private Nutzung und sind für eingefügte Texte verantwortlich. Dazu eine **Melde-E-Mail** für Rechteinhaber (Art. 16 DSA, falls Nutzerinhalte für andere sichtbar werden).
16. **Groq** (falls genutzt): ZDR an, nur Zeilen ohne Nutzerbezug, Anfrage vom Server.

### Stufe c – öffentliche App

1. **Ohne Lizenz keine vollständigen Texte, keine Zeilen-Übersetzungen und kein gemeinsamer Katalog.** Drei Wege:
   - **Lyrics-Lizenz** über einen Anbieter (z. B. Musixmatch, LyricFind; Bedingungen **nicht verifiziert**). Frag ausdrücklich nach Speicherung, **Übersetzungsrecht**, Anzeige einzelner Zeilen auf Lernkarten und Nutzung mit einem LLM. Diese Punkte sind in Standard-Lizenzen oft eingeschränkt (**Einschätzung**).
   - **Direktlizenzen** bei Musikverlagen (die GEMA nennt den Original- bzw. deutschen Subverleger als Ansprechpartner; Suche über <https://online.gema.de/werke/>). Das lohnt sich nur für einen kuratierten Katalog.
   - **„Bring your own lyrics“** (wie Stufe b) plus gemeinfreie Lieder (§ 64: 70 Jahre nach Tod) plus Lieder mit offener Lizenz. Das Geschäftsmodell basiert dann auf Wörterbuch, FSRS und Lern-UX, nicht auf dem Text.
2. **Musikdienste:** Spotify erst mit Firma und ≥250k MAU. Apple nur im MusicKit-Rahmen. Deezer nicht kommerziell. YouTube nur per Data API.
3. **Kommerziell** (Abo, Werbung): Deezer schließt das aus. Bei Groq ändern sich die Vertragsregeln nicht (B2B), die Zusicherung „alle Rechte an Inputs“ wiegt dann aber schwerer.
4. **Recht:**
   - vollständiges Impressum (§ 5 DDG), AGB
   - DSA-Pflichten für Hosting (Meldeverfahren Art. 16, Kontaktstellen)
   - Datenschutz wie in Stufe b, ggf. Minderjährige beachten (Spotify verbietet kindgerichtete Apps)
5. **Vor dem Launch:** eine kurze Prüfung durch eine Fachanwältin oder einen Fachanwalt für Urheber- und Medienrecht, vor allem zu Lizenzvertrag und Zitat- und Privatkopie-Argumenten.

---

## 5. Offene Punkte / nicht verifiziert

- **Musixmatch- und LyricFind-Bedingungen:** Die offiziellen Seiten waren für das Recherche-Werkzeug gesperrt, daher nicht geprüft.
- **GEMA und reine Textanzeige:** Ob die GEMA Liedtexte als Text (ohne Musik) online lizenziert, geht aus den geprüften GEMA-Seiten nicht hervor.
- **Deezer:** Dass keine neuen Apps angelegt werden können, stammt nur aus Sekundärquellen (GitHub-Issues).
- **„Offensichtlich rechtswidrige Vorlage“ (§ 53 Abs. 1):** Ob LRCLIB oder YouTube-Music-Lyrics darunter fallen, ist nicht gerichtlich geklärt.
- **ISRC als CC0-Kerndaten bei MusicBrainz:** Sehr wahrscheinlich, aber nicht wörtlich belegt.
- **YouTube Data API ohne ISRC:** Nicht separat in der API-Referenz geprüft.
- **EuGH C‑703/25 P (DPF-Rechtsmittel):** Stand des Verfahrens nach dem 22.12.2025 unbekannt; in EUR-Lex fand ich kein Urteil und keine Schlussanträge.

---

## Quellen

**Gesetze (DE)**
- UrhG: [§ 2](https://www.gesetze-im-internet.de/urhg/__2.html), [§ 3](https://www.gesetze-im-internet.de/urhg/__3.html), [§ 15](https://www.gesetze-im-internet.de/urhg/__15.html), [§ 16](https://www.gesetze-im-internet.de/urhg/__16.html), [§ 19a](https://www.gesetze-im-internet.de/urhg/__19a.html), [§ 23](https://www.gesetze-im-internet.de/urhg/__23.html), [§ 44a](https://www.gesetze-im-internet.de/urhg/__44a.html), [§ 44b](https://www.gesetze-im-internet.de/urhg/__44b.html), [§ 51](https://www.gesetze-im-internet.de/urhg/__51.html), [§ 53](https://www.gesetze-im-internet.de/urhg/__53.html), [§ 60a](https://www.gesetze-im-internet.de/urhg/__60a.html), [§ 63](https://www.gesetze-im-internet.de/urhg/__63.html), [§ 64](https://www.gesetze-im-internet.de/urhg/__64.html), [§ 87a](https://www.gesetze-im-internet.de/urhg/__87a.html), [§ 87b](https://www.gesetze-im-internet.de/urhg/__87b.html), [§ 97](https://www.gesetze-im-internet.de/urhg/__97.html)
- [§ 5 DDG](https://www.gesetze-im-internet.de/ddg/__5.html) · [§ 25 TDDDG](https://www.gesetze-im-internet.de/ttdsg/__25.html) · [§ 18 MStV](https://www.gesetze-bayern.de/Content/Document/MStV-18)

**EU-Recht**
- [DSGVO (VO (EU) 2016/679)](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:32016R0679): Art. 2, 4, 6, 13, 28, 30, 44–46, ErwG 18, 26
- [InfoSoc-RL 2001/29/EG](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:32001L0029): Art. 3, 5
- [DSM-RL (EU) 2019/790](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:32019L0790): Art. 4
- [DSA (VO (EU) 2022/2065)](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:32022R2065): Art. 6, 16
- [Durchführungsbeschluss (EU) 2023/1795 (EU-US DPF)](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:32023D1795): Art. 1

**Rechtsprechung**
- EuGH C‑5/08 Infopaq: [CELEX 62008CJ0005](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:62008CJ0005) (Rn. 46–48)
- EuGH C‑117/15 Reha Training: [CELEX 62015CJ0117](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:62015CJ0117) (Rn. 41–44)
- EuGH C‑265/16 VCAST: [CELEX 62016CJ0265](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:62016CJ0265) (Rn. 37–39, 51–52)
- EuGH C‑469/17 Funke Medien: [CELEX 62017CJ0469](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:62017CJ0469) (Rn. 56, 64)
- EuGH C‑476/17 Pelham: [CELEX 62017CJ0476](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:62017CJ0476) (Rn. 71–73)
- EuGH C‑516/17 Spiegel Online: [CELEX 62017CJ0516](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:62017CJ0516) (Rn. 78–80)
- EuGH C‑101/01 Lindqvist: [CELEX 62001CJ0101](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:62001CJ0101) (Rn. 47)
- EuG T‑553/23 Latombe: [CELEX 62023TJ0553](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:62023TJ0553) · Rechtsmittel C‑703/25 P: [CELEX 62025CN0703](https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:62025CN0703)
- BGH I ZR 212/10 „Blühende Landschaften“: [PDF](https://www.bundesgerichtshof.de/SharedDocs/Entscheidungen/DE/Zivilsenate/I_ZS/2010/I_ZR_212-10.pdf?__blob=publicationFile&v=1) (Rn. 12)
- BGH I ZR 216/06 „Internet-Videorecorder“: [PDF](https://www.bundesgerichtshof.de/SharedDocs/Entscheidungen/DE/Zivilsenate/I_ZS/2006/I_ZR_216-06.pdf?__blob=publicationFile&v=1) (Leitsatz b)

(Die EU-Texte habe ich im Volltext über den Cellar des Amts für Veröffentlichungen der EU abgerufen, denselben amtlichen Text, den EUR-Lex anzeigt.)

**Aufsichtsbehörden**
- DSK, Anwendungshinweise EU-US DPF, 04.09.2023: <https://datenschutzkonferenz-online.de/media/ah/230904_DSK_Ah_EU_US.pdf>
- EDPB, Information note on data transfers to the US (Juli 2023): <https://www.edpb.europa.eu/system/files/2023-07/edpb_informationnoteadequacydecisionus_en.pdf>
- Offizielle DPF-Liste: <https://www.dataprivacyframework.gov/list> (abgefragt am 29.09.2026)

**Anbieterbedingungen und Dokumentation**
- Spotify:
  - Developer Terms: <https://developer.spotify.com/terms>
  - Developer Policy: <https://developer.spotify.com/policy>
  - Quota modes: <https://developer.spotify.com/documentation/web-api/concepts/quota-modes>
  - Blog-Einträge: [27.11.2024](https://developer.spotify.com/blog/2024-11-27-changes-to-the-web-api) · [15.04.2025](https://developer.spotify.com/blog/2025-04-15-updating-the-criteria-for-web-api-extended-access) · [06.02.2026](https://developer.spotify.com/blog/2026-02-06-update-on-developer-access-and-platform-security) · [23.07.2026](https://developer.spotify.com/blog/2026-07-23-web-api-quota-updates)
  - [Migration Guide Feb. 2026](https://developer.spotify.com/documentation/web-api/tutorials/february-2026-migration-guide) · [Get Playlist Items](https://developer.spotify.com/documentation/web-api/reference/get-playlists-items) · [Embeds](https://developer.spotify.com/documentation/embeds)
  - Nutzerrichtlinien: <https://www.spotify.com/de/legal/user-guidelines/>
- Apple:
  - Developer Program License Agreement (Abschnitt 3.3.6 D): <https://developer.apple.com/support/terms/apple-developer-program-license-agreement/>
  - Apple Music API Songs.Attributes: <https://developer.apple.com/documentation/applemusicapi/songs/attributes-data.dictionary>
  - iTunes Search API: <https://performance-partners.apple.com/search-api>
- YouTube:
  - Nutzungsbedingungen: <https://www.youtube.com/t/terms>
  - API Developer Policies: <https://developers.google.com/youtube/terms/developer-policies>
  - ytmusicapi: <https://github.com/sigma67/ytmusicapi>
- Deezer: Terms of Use <https://developers.deezer.com/termsofuse> · FAQ <https://support.deezer.com/hc/en-gb/articles/360011538897-Deezer-FAQs-For-Developers>
- LRCLIB: <https://lrclib.net/docs> · <https://github.com/tranxuanthang/lrclib>
- MusicBrainz: [Data License](https://musicbrainz.org/doc/About/Data_License) · [Database](https://musicbrainz.org/doc/MusicBrainz_Database) · [Rate Limiting](https://musicbrainz.org/doc/MusicBrainz_API/Rate_Limiting)
- Groq:
  - Services Agreement: <https://console.groq.com/docs/legal/services-agreement>
  - DPA: <https://console.groq.com/docs/legal/customer-data-processing-addendum>
  - Your Data: <https://console.groq.com/docs/your-data>
  - Privacy Policy: <https://groq.com/privacy-policy>
- Supabase: DPA <https://supabase.com/legal/dpa> · Privacy <https://supabase.com/privacy> · Regionen <https://supabase.com/docs/guides/platform/regions>
- GEMA: [Rechte im Berechtigungsvertrag](https://www.gema.de/en/w/help/creators/rights/deed-of-assignment/which-rights-do-i-assign-to-gema-with-the-deed-of-assignment) · [Information „Schutzfähige Bearbeitungen“](https://www.gema.de/fileadmin/user_upload/Musikurheber/Informationen/information_schutzfaehige_bearbeitungen.pdf)

**Sekundärquellen (nur als Hinweis, nicht als Beleg)**
- GitHub-Issues zur geschlossenen Deezer-App-Erstellung, z. B. <https://github.com/FoxxMD/multi-scrobbler/issues/175>
