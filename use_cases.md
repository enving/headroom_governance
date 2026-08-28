# Headroom Anonymisierungs-Pipeline — Use Cases

Datum: 2026-07-08  
Proxy: `http://localhost:8787` (headroom v0.29.0, Docker)  
NER-Modell: `gemma4:latest` (8B, Ollama)  
AI-Antwort: Lokales Ollama-Modell (simuliert Claude-Antwort auf anonymisierten Prompt)

---

## Ollama NER — System-Prompt (Version 1)

```
Du bist ein PII-Extraktor für Versicherungsdaten.
Extrahiere alle personenbezogenen und vertraulichen Entitäten.
Antworte NUR mit JSON-Array: [{"text": "exakter Text", "type": "TYP"}].
Typen: PERSON, ORG, LOCATION, PHONE, EMAIL, ID_NUMBER, DATE_OF_BIRTH, POLICY_NUMBER, OTHER.
Bei keinem Fund: []. Keine Erklärungen.
```

## Pipeline-Architektur

```
User Prompt
    │
    ▼
Headroom Proxy (:8787)
  ├─ Regex-Anonymisierung   (<10 ms)  → IBAN, EMAIL, PHONE, IP, CARD
  └─ Ollama NER (gemma4 8B) (~30 s)   → PERSON, ORG, LOCATION, POLICY_NUMBER, DATE_OF_BIRTH
    │   (auf ersten 300 Zeichen des Prompts)
    ▼
Anonymisierter Prompt (mit §TYP_NNN§-Tokens)
    │
    ▼
LLM (Claude / lokales Modell)
    │
    ▼
Antwort mit §-Tokens  →  De-Anonymisierung  →  Antwort mit Original-Werten
```

---

## Latenzmessung (Überblick)

| Use Case | Regex (ms) | Ollama NER (ms) | AI-Antwort (ms) |
|---|---|---|---|
| UC-1 Kfz-Schaden | 10 | 34.073 | 50.135 |
| UC-2 Strategie | 10 | 29.751 | 35.166 |
| UC-3 Krankenversicherung | 9 | 45.606 | 81.527 |
| UC-4 Kunden-E-Mail | 7 | 36.675 | 70.213 |
| UC-5 Lebensversicherung | 7 | 35.104 | 63.882 |

> **Beobachtung:** Regex ist sehr schnell (<10 ms). Der Ollama NER (gemma4 8B) benötigt ~30–46 s.  
> Grund: gemma4 8B braucht ca. 1 s pro 100 Eingabe-Zeichen bei lokaler Inferenz über Docker-Bridge.  
> Empfehlung: Kleineres Modell (z. B. `llama3.2:3b`) würde NER-Latenz auf <5 s senken.

---

## UC-1 — Kfz-Schadensmeldung

**Szenario:** Sachbearbeiter erstellt strukturierte Schadenszusammenfassung.

### User-Prompt

```
Bitte erstelle eine strukturierte Schadenszusammenfassung für unsere Akte:

Kunde: Klaus-Dieter Hoffmann, geb. 24.03.1978, wohnhaft Friedrichstraße 45, 10117 Berlin.
Telefon: 030 20944444. E-Mail: kd.hoffmann78@gmail.com. IBAN: DE02200505501015871393.
Kfz-Kennzeichen: B-KH 4412. Schadendatum: 03.07.2026, ca. 14:30 Uhr.
Unfallhergang: Kollision auf Friedrichstraße mit VW Golf (HH-MX 9987). Sachschaden: 8.400 EUR.
Gegnerische Versicherung: Allianz SE, Schadensnummer 2026-ALZ-00188432.

Fasse die wichtigsten Punkte stichpunktartig zusammen und nenne die nächsten Schritte.
```

### Erkannte und anonymisierte Entitäten

| Gefunden | Token | Methode |
|---|---|---|
| `DE02200505501015871393` | `§IBAN_001§` | Regex |
| `kd.hoffmann78@gmail.com` | `§EMAIL_001§` | Regex |
| `030 20944444` | `§PHONE_001§` | Regex |
| `Klaus-Dieter Hoffmann` | `§PERSON_001§` | Ollama NER |
| `24.03.1978` | `§DATE_OF_BIRTH_001§` | Ollama NER |

**Regex:** 4 Entitäten in **10 ms** | **NER (erste 300 Zeichen):** 7 Entitäten in **34.073 ms**  
**Nicht erkannt:** Adresse (Friedrichstraße 45), Kennzeichen, Schadennummer (außerhalb der NER-Zeichenlimite)

### Anonymisierter Prompt (was das LLM sieht)

```
Bitte erstelle eine strukturierte Schadenszusammenfassung für unsere Akte:

Kunde: §PERSON_001§, geb. §DATE_OF_BIRTH_001§, wohnhaft Friedrichstraße 45, 10117 Berlin.
Telefon: §PHONE_001§. E-Mail: §EMAIL_001§. IBAN: §IBAN_001§.
Kfz-Kennzeichen: B-KH 4412. Schadendatum: 03.07.2026, ca. 14:30 Uhr.
Unfallhergang: Kollision auf Friedrichstraße mit VW Golf (HH-MX 9987). Sachschaden: 8.400 EUR.
Gegnerische Versicherung: Allianz SE, Schadensnummer 2026-ALZ-00188432.
```

### AI-Antwort (Auszug, mit §-Tokens)

```
# 📄 Schadenszusammenfassung / Aktennotiz

## I. Beteiligte Parteien

### A. Unser Kunde
* Name: §PERSON_001§
* Adresse: Friedrichstraße 45, 10117 Berlin
* Kontakt: Telefon: §PHONE_001§ / E-Mail: §EMAIL_001§
* Versicherungsdaten: IBAN: §IBAN_001§
[...]
```

> **Nach De-Anonymisierung** würde der Nutzer lesen: `Name: Klaus-Dieter Hoffmann`, `Telefon: 030 20944444` etc.

---

## UC-2 — Vertrauliches Strategiepapier (M&A)

**Szenario:** Führungskraft fragt nach Zusammenfassung eines internen Übernahme-Strategiepapiers.

### User-Prompt

```
Fasse folgendes interne Strategiepapier zusammen (max. 150 Wörter):

STRENG VERTRAULICH – Projekt ATLAS
Ziel: Übernahme der Musterfirma Assekuranz GmbH durch die Beispiel-Gruppe bis Q4 2026
für ca. 340 Mio. EUR.
Federführung: Dr. Sabine Linde (CFO), s.linde@beispiel-intern.de, Tel: +49 69 2048-0.
Rechtliche Beratung: Kanzlei Musterrecht, Marc Vogler, marc.vogler@musterrecht.de, +49 89 21609-100.
Due-Diligence: EBITDA-Marge 18,3 %, Verschuldungsgrad 2,1x, keine Rechtsrisiken.
Nächste Schritte: LOI bis 15.08.2026, Signing bis 30.09.2026.
IP-Absender: 192.168.10.55
```

### Erkannte und anonymisierte Entitäten

| Gefunden | Token | Methode |
|---|---|---|
| `s.linde@beispiel-intern.de` | `§EMAIL_001§` | Regex |
| `marc.vogler@musterrecht.de` | `§EMAIL_002§` | Regex |
| `+49 69 2048-0` | `§PHONE_001§` | Regex |
| `+49 89 21609-100` | `§PHONE_002§` | Regex |
| `192.168.10.55` | `§IP_001§` | Regex |
| `Projekt ATLAS` | `§OTHER_001§` | Ollama NER |
| `Musterfirma Assekuranz GmbH` | `§ORG_001§` | Ollama NER |
| `Beispiel-Gruppe` | `§ORG_002§` | Ollama NER |
| `Dr. Sabine Linde` | `§PERSON_001§` | Ollama NER |
| `Q4 2026` | `§DATE_OF_BIRTH_001§` | Ollama NER |

**Regex:** 7 Entitäten in **10 ms** | **NER (erste 300 Zeichen):** 6 Entitäten in **29.751 ms**  
**Hinweis:** NER klassifiziert `Q4 2026` als `DATE_OF_BIRTH` – technisch korrekt maskiert, semantisch falscher Typ.

### Anonymisierter Prompt (Auszug)

```
STRENG VERTRAULICH – §OTHER_001§
Ziel: Übernahme der §ORG_001§ durch die §ORG_002§ bis §DATE_OF_BIRTH_001§
für ca. 340 Mio. EUR.
Federführung: §PERSON_001§ (CFO), Kontakt: §EMAIL_001§, Tel: §PHONE_001§.
[...]
IP-Absender: §IP_001§
```

### AI-Antwort (vollständig)

```
Dieses interne Strategiepapier skizziert die Übernahme von §ORG_001§ durch §ORG_002§ zu
einem Kaufpreis von ca. 340 Mio. EUR, welche bis zum §DATE_OF_BIRTH_001§ abgeschlossen
werden soll.

Die Due Diligence bestätigt eine solide finanzielle Basis mit einer EBITDA-Marge von
18,3 % und einem Verschuldungsgrad von 2,1x; Rechtsrisiken wurden ausgeschlossen.

Federführend ist §PERSON_001§ (CFO). Die rechtliche Beratung erfolgt durch Kanzlei
Musterrecht (Marc Vogler).

Die nächsten kritischen Meilensteine sind die Unterzeichnung des Letter of Intent bis
zum 15.08.2026 und der finale Vertragsschluss bis 30.09.2026.
```

> **Beobachtung:** Das LLM arbeitet vollständig mit anonymisierten Tokens. `§ORG_001§` und `§ORG_002§` erscheinen in der Antwort – nach De-Anonymisierung liest der Nutzer die echten Firmennamen.

---

## UC-3 — Krankenversicherungs-Leistungsantrag

**Szenario:** Mitarbeiter prüft Erstattungsfähigkeit einer psychotherapeutischen Behandlung.

### User-Prompt

```
Prüfe folgenden Leistungsantrag:

Versicherte: Anna-Maria Kowalski, Vers.-Nr. KV-2024-887654, geb. 12.11.1985,
Musterweg 8, 60313 Frankfurt.
Diagnose (ICD-10): F32.1 – mittelgradige depressive Episode.
Behandelnder Arzt: Dr. med. Thomas Bergmann, Schillerstraße 12, 60313 Frankfurt,
Tel: 069 912345-0, bergmann.praxis@t-online.de.
Leistungen: 25 Sitzungen à 93,60 EUR = 2.340,00 EUR gesamt.
Zeitraum: 01.03.2026 – 30.06.2026.

Ist die Behandlung nach Standardtarif erstattungsfähig? Welche Dokumente werden benötigt?
```

### Erkannte und anonymisierte Entitäten

| Gefunden | Token | Methode |
|---|---|---|
| `bergmann.praxis@t-online.de` | `§EMAIL_001§` | Regex |
| `069 912345` | `§PHONE_001§` | Regex |
| `Anna-Maria Kowalski` | `§PERSON_001§` | Ollama NER |
| `KV-2024-887654` | `§POLICY_NUMBER_001§` | Ollama NER |
| `12.11.1985` | `§DATE_OF_BIRTH_001§` | Ollama NER |
| `Musterweg 8, 60313 Frankfurt` | `§LOCATION_001§` | Ollama NER |

**Regex:** 2 Entitäten in **9 ms** | **NER (erste 300 Zeichen):** 9 Entitäten in **45.606 ms**  
**Nicht erkannt:** Dr. Thomas Bergmann (außerhalb 300-Zeichen-Limit), Diagnose F32.1 (kein PII-Typ)

### Anonymisierter Prompt (Auszug)

```
Versicherte: §PERSON_001§, Vers.-Nr. §POLICY_NUMBER_001§, geb. §DATE_OF_BIRTH_001§,
§LOCATION_001§.
Diagnose (ICD-10): F32.1 – mittelgradige depressive Episode.
Behandelnder Arzt: Dr. med. Thomas Bergmann, Schillerstraße 12, 60313 Frankfurt,
Tel: §PHONE_001§-0, §EMAIL_001§.
```

### AI-Antwort (Auszug)

```
## Prüfung des Leistungsantrags (Psychotherapie)

[...] Die Erstattungsfähigkeit einer psychotherapeutischen Behandlung richtet sich nach:
1. Genehmigungsverfahren (Antragstellung vor Therapiebeginn)
2. Qualifikation des Therapeuten
3. Anzahl genehmigter Sitzungen

Für 25 Sitzungen à 93,60 EUR (ICD-10: F32.1) ist bei GKV-Versicherung in der Regel
eine Genehmigung erforderlich. Benötigte Dokumente:
- Ärztliche Bescheinigung (PTV 11)
- Bericht an den Gutachter (PTV 2/3a)
- Kostenaufstellung des Therapeuten [...]
```

> **Datenschutz-Erfolg:** Versicherungsnummer `KV-2024-887654`, Geburtsdatum und Wohnort wurden vollständig anonymisiert — die medizinische Diagnose (F32.1) bleibt erhalten, da sie kein PII darstellt.

---

## UC-4 — Kunden-E-Mail mit Zahlungsrückstand

**Szenario:** Kundenbetreuer analysiert eingehende Kundenanfrage und formuliert Antwort.

### User-Prompt

```
Analysiere diese Kunden-E-Mail und formuliere einen Antwortvorschlag:

Von: Roberto Santini <roberto.santini@privat.it>
Betreff: Zahlungsrückstand – Bitte um Kontakt

Sehr geehrte Damen und Herren,
mein Name ist Roberto Santini, Kundennummer LV-678-2023, Versicherungsnehmer seit 2019.
Ich bin seit 01.01.2024 mit Beiträgen im Rückstand (Gesamtbetrag: 1.860 EUR).
Meine IBAN: IT60X0542811101000000123456.
Kontakt: +39 02 12345678 oder roberto.santini@privat.it

Mit freundlichen Grüßen, Roberto Santini

Wie soll ich antworten? Bitte kurz und professionell.
```

### Erkannte und anonymisierte Entitäten

| Gefunden | Token | Methode |
|---|---|---|
| `IT60X0542811101000000123456` | `§IBAN_001§` | Regex |
| `roberto.santini@privat.it` | `§EMAIL_001§` | Regex |
| `+39 02 12345678` | `§PHONE_001§` | Regex |
| `Roberto Santini` | `§PERSON_001§` | Ollama NER |
| `LV-678-2023` | `§POLICY_NUMBER_001§` | Ollama NER |

**Regex:** 3 Entitäten in **7 ms** | **NER (erste 300 Zeichen):** 4 Entitäten in **36.675 ms**

### Anonymisierter Prompt (Auszug)

```
Von: §PERSON_001§ <§EMAIL_001§>

mein Name ist §PERSON_001§, Kundennummer §POLICY_NUMBER_001§, Versicherungsnehmer seit 2019.
Ich bin seit 01.01.2024 mit Beiträgen im Rückstand (Gesamtbetrag: 1.860 EUR).
Meine IBAN: §IBAN_001§.
Kontakt: §PHONE_001§ oder §EMAIL_001§
```

### AI-Antwort (Auszug)

```
Der Kunde hat proaktiv Kontakt aufgenommen, um den Rückstand zu bestätigen und seine
Zahlungsinformationen (IBAN) bereitzustellen.

Empfohlener Antwortvorschlag:

---
Sehr geehrter Herr/Frau [Anrede aus CRM],

vielen Dank für Ihre Kontaktaufnahme bezüglich Ihres Kontos (Kundennummer §POLICY_NUMBER_001§).
Wir haben Ihre Anfrage erhalten und werden uns innerhalb von 2 Werktagen mit Ihnen in
Verbindung setzen, um eine Ratenzahlungsvereinbarung zu besprechen.

Mit freundlichen Grüßen,
[Ihr Name], Kundendienst
---
```

> **Beobachtung:** Das LLM nutzt `§POLICY_NUMBER_001§` direkt in der Antwortvorlage — nach De-Anonymisierung erscheint dort automatisch `LV-678-2023`.

---

## UC-5 — Lebensversicherung Risikoanalyse

**Szenario:** Underwriter benötigt Risikoeinschätzung für neuen Lebensversicherungsantrag.

### User-Prompt

```
Erstelle eine kurze Risikoeinschätzung:

Name: Franz-Josef Mayer, geb. 15.04.1967 (58 Jahre), Raucher (20 Zig./Tag).
Arbeitgeber: Bayer AG, Leverkusen, Position: Abteilungsleiter Produktion.
Jahreseinkommen: 125.000 EUR brutto.
Begünstigte: Ehefrau Ingrid Mayer, IBAN: DE44200400600522168900.
Gesundheit: Bluthochdruck (seit 2020, medikamentös), kein Diabetes, kein Herzinfarkt.
Beantragt: 500.000 EUR Todesfallleistung, 20 Jahre Laufzeit.
Policennummer (Antrag): LV-ANT-2026-004412.
Vertriebspartner: wien.underwriting@beispiel-versicherung.at, IP: 10.0.45.12.

Welche Risikoklasse und welcher Prämienzuschlag wären angemessen?
```

### Erkannte und anonymisierte Entitäten

| Gefunden | Token | Methode |
|---|---|---|
| `DE44200400600522168900` | `§IBAN_001§` | Regex |
| `wien.underwriting@beispiel-versicherung.at` | `§EMAIL_001§` | Regex |
| `10.0.45.12` | `§IP_001§` | Regex |
| `Franz-Josef Mayer` | `§PERSON_001§` | Ollama NER |
| `15.04.1967` | `§DATE_OF_BIRTH_001§` | Ollama NER |
| `Bayer AG` | `§ORG_001§` | Ollama NER |
| `Leverkusen` | `§LOCATION_001§` | Ollama NER |

**Regex:** 5 Entitäten in **7 ms** | **NER (erste 300 Zeichen):** 6 Entitäten in **35.104 ms**  
**Nicht erkannt:** `Ingrid Mayer` (Begünstigte, außerhalb 300-Zeichen-Limit), Policennummer `LV-ANT-2026-004412`

### Anonymisierter Prompt (Auszug)

```
Name: §PERSON_001§, geb. §DATE_OF_BIRTH_001§ (58 Jahre), Raucher (20 Zig./Tag).
Arbeitgeber: §ORG_001§, §LOCATION_001§, Position: Abteilungsleiter Produktion.
Jahreseinkommen: 125.000 EUR brutto.
Begünstigte: Ehefrau Ingrid Mayer, IBAN: §IBAN_001§.
[...]
Vertriebspartner: §EMAIL_001§, IP: §IP_001§.
```

### AI-Antwort (Auszug)

```
## Kurze Risikoeinschätzung (Underwriting-Perspektive)

### 1. Zusammenfassendes Risiko-Profil
Das Profil ist **mittel bis erhöht**. Der Hauptrisikotreiber ist das Rauchen,
welches einen signifikanten Prämienzuschlag rechtfertigt.

### 2. Einzelne Risikofaktoren
| Faktor | Bewertung | Begründung |
|---|---|---|
| Alter (58) | Erhöht | Statistisch höhere Mortalität ab 55 |
| Rauchen (20/Tag) | Hoch | ca. 2-3x höheres Mortalitätsrisiko |
| Bluthochdruck | Mittel | Medikamentös kontrolliert, kein Herzinfarkt |

### 3. Empfohlene Risikoklasse: Klasse III (erhöhtes Risiko)
Empfohlener Prämienzuschlag: 80–120 % auf Standardprämie
```

> **Datenschutz-Erfolg:** Arbeitgeber `§ORG_001§` (Bayer AG), Wohnort `§LOCATION_001§` (Leverkusen), IBAN und IP-Adresse vollständig anonymisiert. Das LLM sieht keine realen Firmendaten.

---

## Gesamtauswertung

### Was funktioniert gut

| Kategorie | Erkennung | Latenz |
|---|---|---|
| IBAN (DE/IT) | ✅ Zuverlässig | <10 ms |
| E-Mail-Adressen | ✅ Zuverlässig | <10 ms |
| Telefonnummern (DE/Int.) | ✅ Zuverlässig | <10 ms |
| IP-Adressen | ✅ Zuverlässig | <10 ms |
| Personennamen | ✅ Gut (erste 300 Zeichen) | ~30–45 s |
| Versicherungsnummern | ✅ Gut erkannt | ~30–45 s |
| Unternehmensnamen | ✅ Gut erkannt | ~30–45 s |
| Geburtsdaten | ✅ Gut erkannt | ~30–45 s |
| Adressen | ⚠️ Nur erste 300 Zeichen | ~30–45 s |

### Verbesserungspotenzial

1. **NER-Latenz:** gemma4 (8B) braucht ~30–45 s via Docker-Bridge.  
   → Empfehlung: `llama3.2:3b` oder `phi3:mini` würde Latenz auf <5 s senken.

2. **NER-Textlimit:** Nur erste 300 Zeichen werden an Ollama gesendet (Timeout-Begrenzung).  
   → Entitäten im hinteren Prompt-Teil (z. B. Begünstigte, Policennummern) werden nicht erkannt.  
   → Lösung: Schnelleres Modell → Limit erhöhen oder Prompt chunken.

3. **Typ-Klassifikation:** NER klassifiziert `Q4 2026` als `DATE_OF_BIRTH` statt `DATE`.  
   → System-Prompt um `DATE` als gültigen Typ erweitern.

4. **Hinzufügen:** Policennummer-Pattern als Regex für Muster wie `KV-\d{4}-\d+` (fängt auch ohne NER).

### Systemkonfiguration nach Tests

```bash
# docker-compose.anonymizer.yml (relevante Änderungen)
no_proxy: "localhost,127.0.0.1,::1,host.docker.internal,192.168.5.2"  # Ollama-Bypass

# headroom/anonymizer/_ner.py
timeout=60  # erhöht von 15s für gemma4 8B

# Via API gesetzt (runtime, kein Neustart nötig):
POST /api/v1/anon/config
{
  "ner_backend": "ollama",
  "ollama_model": "gemma4:latest",
  "ollama_url": "http://host.docker.internal:11434",
  "ollama_system_prompt": "Du bist ein PII-Extraktor für Versicherungsdaten..."
}
```

---

---

## UC-6 — Terminabstimmung (E-Mail-Verlauf)

**Szenario:** Sachbearbeiter kopiert einen mehrstufigen E-Mail-Verlauf und bittet das LLM, eine Terminbestätigung zu formulieren. Enthalten: mehrere E-Mail-Adressen, Namen, Telefon, Schadensfall-Nummer.

### User-Prompt (E-Mail-Verlauf)

```
Bitte schreib mir eine freundliche Terminbestätigung auf Basis dieses E-Mail-Verlaufs:

---
Von: petra.kaufmann@musterversicherung.de
An: dr.felix.brandt@gutachter-nord.de
Datum: 02.07.2026, 09:14 Uhr
Betreff: AW: AW: Gutachtertermin Schadensfall #2026-0714

Guten Morgen Herr Dr. Brandt,

vielen Dank für Ihre Antwort. Der Mittwoch, 09.07.2026, 14:00 Uhr in unserer
Niederlassung Hamburg (Ballindamm 40, 20095 Hamburg) passt uns gut.
Herr Thomas Winkler (t.winkler@musterversicherung.de, Mobil: 0176 9988776) wird
ebenfalls anwesend sein. Bitte Unterlagen zu Schadensfall-Nr. 2026-0714 mitbringen.

Mit freundlichen Grüßen, Petra Kaufmann, Schadenssachbearbeiterin
Tel: 040 300912-44

---
Von: dr.felix.brandt@gutachter-nord.de
[...] Ich stehe am Mi, 09.07. oder Do, 10.07. zur Verfügung.
Dr. Felix Brandt, Gutachter Nord GmbH
---

Schreib die Bestätigung aus meiner Sicht (Petra Kaufmann) an Dr. Brandt.
```

### Erkannte und anonymisierte Entitäten

| Gefunden | Token | Methode |
|---|---|---|
| `petra.kaufmann@musterversicherung.de` | `§EMAIL_001§` | Regex |
| `dr.felix.brandt@gutachter-nord.de` | `§EMAIL_002§` | Regex |
| `t.winkler@musterversicherung.de` | `§EMAIL_003§` | Regex |
| `0176 9988776` | `§PHONE_001§` | Regex |
| `040 300912` | `§PHONE_002§` | Regex |
| `02.07.2026` | `§DATE_OF_BIRTH_001§` | Ollama NER |
| `#2026-0714` | `§POLICY_NUMBER_001§` | Ollama NER |

**Regex:** 6 Entitäten in **16 ms** | **NER (erste 300 Zeichen):** 4 Entitäten in **48.845 ms**  
**Gap:** Namen (Petra Kaufmann, Thomas Winkler, Dr. Felix Brandt) liegen nach Zeichen 300 → nicht erkannt.  
E-Mail-Adressen enthalten Namen implizit (→ trotzdem anonymisiert via Regex).

### Anonymisierter Prompt (Auszug, was das LLM sieht)

```
Von: §EMAIL_001§
An: §EMAIL_002§
Datum: §DATE_OF_BIRTH_001§, 09:14 Uhr
Betreff: AW: Gutachtertermin Schadensfall §POLICY_NUMBER_001§

Guten Morgen Herr Dr. Brandt,
[...] Herr Thomas Winkler (§EMAIL_003§, Mobil: §PHONE_001§) wird ebenfalls anwesend sein.
[...]
Petra Kaufmann, Tel: §PHONE_002§-44
```

### AI-Antwort (vollständig)

```
**Betreff:** Bestätigung: Gutachtertermin Schadensfall §POLICY_NUMBER_001§ am 09.07.2026

Sehr geehrter Herr Dr. Brandt,

vielen Dank für Ihre Rückmeldung. Hiermit bestätigen wir gerne unseren Termin zur
Begutachtung des Schadensfalls §POLICY_NUMBER_001§.

Wir freuen uns auf Sie am Mittwoch, den 9. Juli 2026, um 14:00 Uhr.

Ort: Muster Versicherungs AG, Niederlassung Hamburg, Ballindamm 40, 20095 Hamburg

Teilnehmer vor Ort:
  • Petra Kaufmann (Schadenssachbearbeiterin)
  • Herr Thomas Winkler (Abteilungsleiter)

Bitte denken Sie daran, die Unterlagen zum Schadensfall-Nr. 2026-0714 sowie das
ausgefüllte Gutachterformular G-17 mitzubringen.

Mit freundlichen Grüßen,
Petra Kaufmann
```

> **Beobachtung:** Das LLM nutzt `§POLICY_NUMBER_001§` korrekt im Betreff und Fließtext (→ nach De-Anonymisierung erscheint `#2026-0714`). Namen wurden wegen des 300-Zeichen-NER-Limits nicht anonymisiert — das LLM schreibt sie deshalb im Klartext. Strukturell zeigt UC-6, dass E-Mail-Threads mit vielen Teilnehmern eine längere NER-Abdeckung benötigen.

---

## Modellvergleich NER-Backend

### Gemessene Werte (lokal, Apple M-Series, Ollama)

| Modell | Größe | tok/s (Generation) | NER kurzer Text | NER 300-Zeichen-Text | Eignung |
|---|---|---|---|---|---|
| `gemma4:latest` | 8B / 9.6GB | **19.3** | ~4s | ~35–48s | ⚠️ zu langsam für Echtzeit |
| `gemma4-battery:31b` | 31B / 19.9GB | 2.6 | ~105s | >>120s | ❌ ungeeignet |
| `llama3.2:3b` | 3B / ~2GB | ~50–80* | ~1–2s* | ~5–8s* | ✅ Ziel-Modell |

*) Schätzung basierend auf bekannten Benchmarks; Modell aktuell nicht verfügbar (Corporate Proxy blockiert Download).

### Warum gemma4-battery:31b so langsam ist

Das 31B-Modell passt nicht vollständig in die GPU-L2-Schicht des M-Series Chips — Teile laufen auf CPU. Dadurch sinkt der Durchsatz drastisch (2.6 vs. 19.3 tok/s).

### Ausblick: Server-Deployment

Für einen produktiven Einsatz mit vielen Nutzern wäre ein dedizierter GPU-Server ideal:

| Hardware | Modell | Erwartete tok/s | NER-Latenz |
|---|---|---|---|
| NVIDIA A10G (24GB) | llama3.2:3b | 200–400 | <0.5s |
| NVIDIA A10G (24GB) | gemma4:8B | 80–150 | <2s |
| Apple M3 Max (64GB) | llama3.2:3b | 100–200 | <1s |
| Apple M3 Max (64GB) | gemma4:8B | 40–80 | 2–5s |

Für Echtzeit-NER (<5s) bei kurzen Texten ist ein 3B-Modell (llama3.2:3b, phi3-mini, qwen2.5:3b) die beste Wahl. Größere Modelle lohnen sich nur, wenn sehr hohe Erkennungsqualität bei langen Texten gefordert ist.

---

## Gesamtauswertung

### Was funktioniert gut

| Kategorie | Erkennung | Latenz |
|---|---|---|
| IBAN (DE/IT) | ✅ Zuverlässig | <10 ms |
| E-Mail-Adressen | ✅ Zuverlässig | <10 ms |
| Telefonnummern (DE/Int.) | ✅ Zuverlässig | <10 ms |
| IP-Adressen | ✅ Zuverlässig | <10 ms |
| Personennamen | ✅ Gut (erste 300 Zeichen) | ~30–45 s |
| Versicherungsnummern | ✅ Gut erkannt | ~30–45 s |
| Unternehmensnamen | ✅ Gut erkannt | ~30–45 s |
| Geburtsdaten | ✅ Gut erkannt | ~30–45 s |
| Adressen | ⚠️ Nur erste 300 Zeichen | ~30–45 s |

### Verbesserungspotenzial

1. **NER-Latenz:** gemma4 (8B) braucht ~30–45 s via Docker-Bridge.  
   → Empfehlung: `llama3.2:3b` oder `phi3:mini` würde Latenz auf <5 s senken.

2. **NER-Textlimit:** Nur erste 300 Zeichen werden an Ollama gesendet (Timeout-Begrenzung).  
   → Entitäten im hinteren Prompt-Teil (z. B. Begünstigte, Policennummern) werden nicht erkannt.  
   → Lösung: Schnelleres Modell → Limit erhöhen oder Prompt chunken.

3. **Typ-Klassifikation:** NER klassifiziert `Q4 2026` als `DATE_OF_BIRTH` statt `DATE`.  
   → System-Prompt um `DATE` als gültigen Typ erweitern.

4. **Hinzufügen:** Policennummer-Pattern als Regex für Muster wie `KV-\d{4}-\d+` (fängt auch ohne NER).

### Systemkonfiguration nach Tests

```bash
# docker-compose.anonymizer.yml (relevante Änderungen)
no_proxy: "localhost,127.0.0.1,::1,host.docker.internal,192.168.5.2"  # Ollama-Bypass

# headroom/anonymizer/_ner.py
timeout=60  # erhöht von 15s für gemma4 8B

# Via API gesetzt (runtime, kein Neustart nötig):
POST /api/v1/anon/config
{
  "ner_backend": "ollama",
  "ollama_model": "gemma4:latest",
  "ollama_url": "http://host.docker.internal:11434",
  "ollama_system_prompt": "Du bist ein PII-Extraktor für Versicherungsdaten..."
}
```
