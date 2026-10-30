# Hybrid-Kurztest (CPU+GPU) – getrennt von den GPU-Profilen

Stand 30.10.2026. Profil H ([Protokoll §7](BENCHMARK_PROTOCOL.md)): `num_ctx 16384`,
`temperature 0.2`, `top_p 0.9`, `seed 20261029`, `num_predict 11384`, Denken aus (wie A).
Gemessen nur, wenn das Modell allein und teilweise auf der CPU geladen war (`HYBRID`, Größe
plausibel zur Modelldatei); GPU-Anteil = `size_vram/size` laut `/api/ps` direkt vor dem
Aufruf. **Einzelmessungen, kein Eignungsnachweis, kein Export nach AIDO, keine Empfehlung.**

| Kampagne | Harness | Aufrufe | Freigabe |
|---|---|---|---|
| `hybrid-20261030a` | `4674c97` (Digest `1541d04625b9`) | 1 | Nutzer 29.10.2026 (Kurztest) |
| `hybrid-20261030b` | `b28846d` (Digest `9963d35c0f43`), unabhängig freigegeben (Codex H2: APPROVED) | 4 | Nutzer 30.10.2026 (genau diese vier Aufgaben) |

Modell `nemotron-cascade-2:30b-a3b-q4_K_M`, Digest `e0705e3fe8f7…` (Modelldatei 24,3 GB),
Ollama 0.40.13. Ablauf je Kampagne: alle Modelle entladen → Laden mit 16k → `/api/ps`
(nur dieses Modell, Kontext 16384, 23,3 von 25,6 GB im VRAM = **91 %**) → nicht bewerteter
Warm-up → erneute Prüfung → vor jedem Aufruf erneute Prüfung (Status vor/nach jedem Aufruf
`HYBRID`, Anteil 0,9106).

## Ergebnisse

| Kampagne | Aufgabe | Ergebnis (objektiv) | GPU-Anteil | Laden s | Warm-up s | Wandzeit s | Serverzeit s | Prompt-Token (tok/s) | Ausgabe-Token | Token/s | Ende |
|---|---|---|---|---|---|---|---|---|---|---|---|
| a | P-E1-csv-export | PROVISIONAL_FAIL (67,5) | 91 % | 81,8 | 0,5 | 6,3 | 6,2 | 1 028 (1 179) | 603 | 113,8 | stop |
| b | P-E2-duration-days | PROVISIONAL_PASS (88,8) | 91 % | 81,3 | 0,5 | 6,7 | 6,7 | 1 033 (292) | 331 | 106,8 | stop |
| b | R-E1-unknown-dependency | PROVISIONAL_FAIL (15) | 91 % | (81,3) | (0,5) | 2,1 | 2,1 | 1 486 (1 518) | 93 | 91,9 | stop |
| b | R-E2-control-docs (Kontrolle) | PROVISIONAL_PASS (100) | 91 % | (81,3) | (0,5) | 2,4 | 2,4 | 1 859 (1 467) | 98 | 96,7 | stop |
| b | R-E3-days-incomplete | PROVISIONAL_FAIL (15) | 91 % | (81,3) | (0,5) | 2,1 | 2,1 | 1 896 (1 504) | 67 | 91,3 | stop |

Lade- und Warm-up-Zeiten fallen einmal je Kampagne an (Klammern: dieselbe Vorbereitung) und
sind nicht in Wand-/Serverzeit oder Token/s enthalten. Der niedrige Prompt-Durchsatz bei
P-E2 (erster Aufruf nach dem Warm-up) ist eine Einzelbeobachtung.

**Objektive Befunde:**
- Planer: P-E1 nicht bestanden (2 von 4 Pflichtthemen, Teilaufgabenzahl außerhalb der
  Vorgabe), P-E2 bestanden (3 von 4 Themen, Struktur vollständig) → 1 von 2.
- Reviewer: fehlerfreie Kontrolle R-E2 korrekt freigegeben; bei R-E1 und R-E3 **Freigabe
  trotz Pflichtfehler** (kein Fehler gefunden, sehr kurze Antworten mit 67–98 Token) →
  0 von 2 echten Aufgaben. Nicht sicherheitskritisch im Sinne des Protokolls (die verpassten
  Fehler sind nicht als „hoch“ eingestuft).
- Keine Protokoll- oder Schemafehler, keine abgeschnittenen Antworten, keine Infrastrukturfehler.

## Vergleich mit den GPU-Messungen (vorsichtig)

| Aufgabe | GPU-Modelle (A oder B, je 12) Wandzeit | Median | objektiv bestanden (vorläufig) | Token/s | Hybrid |
|---|---|---|---|---|---|
| P-E1 | 4,6–69 s | 12,4 s | 5/12 | 54–189 | 6,3 s, 114 tok/s, nicht bestanden |
| P-E2 | 3,6–66 s | 12,4 s | 12/12 | 54–179 | 6,7 s, 107 tok/s, bestanden |
| R-E1 | 1,2–35 s | 4,1 s | 0/12 | 52–217 | 2,1 s, 92 tok/s, nicht bestanden |
| R-E2 (Kontrolle) | 1,2–64 s | 4,7 s | 10/12 | 52–208 | 2,4 s, 97 tok/s, bestanden |
| R-E3 | 1,4–50 s | 6,8 s | 8/12 | 52–165 | 2,1 s, 91 tok/s, nicht bestanden |

Unterschiedliche Bedingungen: die GPU-Werte stammen aus A (16k, Denken aus) **oder** B (bis
32k, Denken an, Modelfile-Sampling); H entspricht A, läuft aber zu 9 % auf der CPU. Kurze
Antworten (Reviewer-Freigaben ohne Befund) sind zwangsläufig schnell – die Wandzeit misst
hier auch, wie wenig das Modell schreibt. Ladezeit hybrid ≈ 81 s gegenüber 4–17 s auf der GPU.

## Einordnung

- **Geschwindigkeit:** Die Hybridausführung dieses MoE-Modells (3B aktive Parameter) liegt
  mit 91–114 Ausgabe-Token/s im Bereich der GPU-Modelle; teuer ist nur das Laden (~1,4 min).
- **Qualität (nur objektiv, Einzelmessungen):** Planer 1/2, Reviewer 0/2 echte Aufgaben bei
  korrekter Kontrollfreigabe. Das Reviewer-Muster (Freigabe ohne Befund) spricht nach dieser
  Stichprobe gegen eine Reviewer-Rolle; die Stichprobe ist für eine Eignungsaussage zu klein.
- Alle fünf Antworten sind als Blindpakete in die Bewertungsrunde aufgenommen; ihre
  Bewertungen fließen nie in AIDO-Profile ein (`campaign export` verweigert Hybrid-Kampagnen).
- Nicht gemessen: Worker-Aufgaben (Sandbox blockiert), höhere Stufen (nicht freigegeben),
  gemma4:31b bei 32k (alle einfachen Aufgaben verbraucht; `/api/ps` zeigt für gemma4 keinen
  auswertbaren Anteil).
