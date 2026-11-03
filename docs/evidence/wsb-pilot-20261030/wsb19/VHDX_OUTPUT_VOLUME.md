# WSB18-3 Variante A – eigenes VHDX-Laufwerk fester Größe für die Sandbox-Ausgabe

Stand 03.11.2026, abends. Code `1c20fd2` (Umsetzung `90c8bf8`, Pilotfall `8c0a819`, interne Prüfung SUB19 → `1c20fd2`). **Es wurde
kein VHDX erstellt, eingebunden oder formatiert und keine Volume-Konfiguration geändert.**

## 1. Technische Bewertung

**Geeignet.** Ein VHDX vom Typ *fixed* reserviert seine Größe beim Anlegen vollständig; das NTFS
darin kann nicht wachsen. Die beschreibbare Gast-Freigabe liegt dann ausschließlich auf diesem
Volume → die **Host-Belegung durch den Gast ist durch die Volume-Größe begrenzt** (VHDX-Datei
fester Größe, z. B. 1 GiB), unabhängig von Abfrageintervallen oder blockierten Aufrufen. Der
Code prüft Volume-Größe ≤ Maximum, Bustyp *FileBackedVirtual* und das Windows-Gerät
„Msft / Virtual Disk“; ob das VHDX *fixed* ist und **auf `C:` liegt** (nicht auf einer
Netzfreigabe oder einem Wechselmedium), stellt die Einrichtung sicher und prüft der Betreiber
mit `Get-DiskImage` (Plan §3 Schritt 3). Die 16-MiB-Schwelle und die
Untergrenze freien Speichers bleiben als zusätzliche (weiche) Erkennung erhalten.

Geprüfte Fakten dieses Systems (nur lesend):

| Punkt | Befund |
|---|---|
| Windows | 11 Pro, Build 26200 |
| Konto `darts` | **kein lokaler Administrator** (Administratoren: `Admin`, `Administrator`) → Anlegen/Einbinden braucht die Anmeldung eines Admin-Kontos (UAC) |
| Werkzeuge | `diskpart` vorhanden, `Mount-DiskImage`/`Dismount-DiskImage` vorhanden; Hyper-V-Modul (`New-VHD`) **nicht** vorhanden → Anlegen per `diskpart` |
| Volumes | `C:` NTFS 237 GB (169 GB frei), `D:` Wechselmedium, `Z:` Netzlaufwerk; **keines davon wird benutzt** |
| Identität ohne Admin | `GetVolumeInformationW` (Label, Seriennummer, NTFS), `GetVolumeNameForVolumeMountPointW` (Volume-GUID), `GetDiskFreeSpaceExW` (Größe), `IOCTL_STORAGE_QUERY_PROPERTY` (Bustyp) funktionieren ohne Admin; `C:` meldet Bustyp 17 (NVMe), ein VHDX meldet 15 (*FileBackedVirtual*) |

**Administratorrechte:** einmalig zum Anlegen + Formatieren; **zusätzlich nach jedem Neustart** zum
erneuten Einbinden (eingebundene VHDX bleiben über einen Neustart nicht erhalten). Optional lässt
sich das Einbinden über eine geplante Aufgabe beim Systemstart (Konto SYSTEM) automatisieren –
das ist eine dauerhafte Systemänderung und braucht eine eigene Freigabe; ohne sie bleibt das
Einbinden ein manueller Admin-Schritt (2 Befehle). Für den laufenden Betrieb (Treiber, Pilot)
sind **keine** Admin-Rechte nötig.

Variante B (Ergebnis über die Standardausgabe von `wsb exec`): laut Microsoft-Dokumentation
liefert `wsb exec` derzeit keine Prozessausgabe zurück; die CLI-Hilfe dieses Systems nennt keine
Ausgabeoption, und unsere Implementierung startet den Client bewusst mit `stdout=DEVNULL`.
→ **verworfen, keine Live-Probe.** Variante E bleibt nicht freigegeben.

## 2. Sicherheitsanforderungen und Umsetzung

| Anforderung | Umsetzung |
|---|---|
| eigenes, nur für AIDO bestimmtes VHDX; kein privates/produktives Volume, kein DevShare | neue Datei `%LOCALAPPDATA%\AIDO-WSB-Volume\aido-wsb-out.vhdx`; Prüfung verlangt Bustyp *FileBackedVirtual*, festen Datenträger, Größe ≤ genehmigtes Maximum (schließt `C:`/`Z:` aus); UNC/Netz/Wechselmedien waren schon vorher abgelehnt |
| feste, begrenzte Host-Belegung | `type=fixed`, 1 GiB; `max_volume_bytes` (≤ 8 GiB) in der genehmigten Spezifikation |
| Größenbegrenzung / Ressourcenerschöpfung | Gast kann höchstens das Volume füllen; Treiber verweigert jeden Start bei < `min_free_bytes` (64 MiB) frei; `C:` bleibt unberührt |
| sichere Laufwerks-/Volume-Identität | `output-volume.json` pinnt Volume-GUID, Seriennummer, Label, Maximum; zusätzlich Gerät „Msft / Virtual Disk“; geprüft in `preflight`, beim Staging **und** unmittelbar vor jedem Start (`recheck_staged`, Volume zuerst); Laufwerksbuchstabe vorher als lokal/fest geprüft, Kette ohne Links ab Laufwerkswurzel. Restgrenze: die Fakten stammen aus mehreren Abfragen desselben Buchstabens; ein Umhängen dazwischen braucht Admin-Rechte; nach dem Start hält `OutputWatch` ein Handle auf den Ordner |
| keine Erweiterung der Freigaben | weiterhin genau drei Freigaben; nur der Host-Pfad der Ausgabe ändert sich auf `<W:>\AIDO-WSB-OUT\<run-id>\out`; die Konfigurationsprüfung verlangt genau dieses Layout |
| Links, Hardlinks, ADS | unveränderte Prüfungen (Handle-relativ, ohne Folgen, ADS/Hardlink erkannt); Hardlinks können zudem nur noch auf Dateien **innerhalb** des VHDX zeigen |
| Bindung an Code-/Konfigurationsstand | Release-Block enthält zusätzlich `output_volume` = SHA-256 der Spezifikation; Ausführung verweigert ohne Volume oder bei abweichender Spezifikation |
| Abbruch, Neustart, unvollständiges Cleanup | fehlt das Volume (Neustart, ausgehängt) oder ändert es sich → Verweigerung vor jedem Start; ein Lauf-Ordner wird nie wiederverwendet; das Journal-Gate (`unresolved`) verlangt nach Abbruch eine ausdrückliche Bestätigung; ein volles Volume stoppt die Serie, bis der betroffene Lauf-Ordner entfernt ist |
| keine Inhaltsanalyse durch den Host | Ordner mit „nicht inhaltsindiziert“ (`attrib +I`) anlegen; `W:` in der Windows-Suche ausschließen (bei „Erweitert“-Modus) und aus Sicherung/Dateiversionsverlauf ausnehmen; Laufwerk nicht im Explorer öffnen (Vorschau/Miniaturen würden Gast-Dateien parsen); Defender-Prüfung beim Zugriff bleibt erwünscht |
| Speicherort der VHDX-Datei | `%LOCALAPPDATA%\AIDO-WSB-Volume\` (Laufzeitdaten unter LocalAppData sind freigegeben; bewusst nicht unter `Projects`, damit 1 GiB nicht in Projektsicherungen landet) |

Codeumfang (ohne Admin, offline getestet): `wsb.py` +≈190 Zeilen (Volume-Fakten, Spezifikation,
Prüfung, Layout), `wsb_pilot.py` +≈90 (Volume-Weitergabe, Fall `volume-fill`, `volume-spec`),
`wsbdriver.py`/`runner.py` +≈40 (Pflicht-Volume, Release-Bindung, Offenlegung); Tests +≈260.

## 3. Einrichtungsplan (nur nach ausdrücklicher Freigabe; Admin-Konto)

Voraussetzung: keine AIDO-Instanz, keine Sandbox (`wsb list` leer), Laufwerksbuchstabe `W:` frei
(sonst einen anderen freien Buchstaben wählen und überall einsetzen).

1. **Anlegen** (Admin-PowerShell; `diskpart`-Skript aus Datei):
   ```
   mkdir "C:\Users\Darts\AppData\Local\AIDO-WSB-Volume"
   # diskpart /s create.txt mit:
   create vdisk file="C:\Users\Darts\AppData\Local\AIDO-WSB-Volume\aido-wsb-out.vhdx" maximum=1024 type=fixed
   select vdisk file="C:\Users\Darts\AppData\Local\AIDO-WSB-Volume\aido-wsb-out.vhdx"
   attach vdisk
   create partition primary
   format fs=ntfs label="AIDO-WSB-OUT" quick
   assign letter=W
   ```
2. **Ordner und Rechte** (Admin): `mkdir W:\AIDO-WSB-OUT`;
   `icacls W:\AIDO-WSB-OUT /inheritance:r /grant:r "DART-PC\darts:(OI)(CI)M" "SYSTEM:(OI)(CI)F" "Administratoren:(OI)(CI)F"`
   (geerbte Einträge für *Benutzer*/*Authentifizierte Benutzer* entfernt); `icacls W:\AIDO-WSB-OUT`
   zur Kontrolle; `attrib +I W:\AIDO-WSB-OUT`.
3. **Kontrolle und Spezifikation** (als `darts`, nur lesend): `Get-DiskImage -ImagePath "<vhdx>"`
   (angeschlossen, Größe 1 GiB, Pfad auf `C:`), dann
   `python -m aido.sandbox.wsb_pilot volume-spec --drive W:` → Ausgabe prüfen (Hinweis `review`
   beachten), Block `output_volume` als `%LOCALAPPDATA%\AIDO-WSB-Pilot\output-volume.json`
   speichern (neu, nicht überschreiben).
4. **Nach jedem Neustart** (Admin): `Mount-DiskImage -ImagePath "<vhdx>"`; Laufwerksbuchstabe
   prüfen (`Get-DiskImage "<vhdx>" | Get-Disk | Get-Partition`), falls nicht `W:`:
   `… | Get-Partition | Set-Partition -NewDriveLetter W`; dann `volume-spec` erneut – GUID und
   Seriennummer müssen unverändert sein (sonst verweigert der Treiber, fail-closed).

**Fehlerbehandlung:** schlägt ein `diskpart`-Schritt fehl → `detach vdisk`, erst danach Datei
löschen, neu beginnen. Buchstabe belegt → anderen wählen. `volume-spec` verweigert → nichts
speichern, Ursache klären (Bustyp, Gerät, Größe, Label). Volume voll (Serie stoppt bei < 64 MiB
frei) → betroffenen Lauf-Ordner `W:\AIDO-WSB-OUT\<id>` entfernen (ohne Linkverfolgung), bisherige
Ausgaben vorher als Nachweis sichern, soweit klein. **Rückbau:** `output-volume.json` umbenennen
(Treiber verweigert sofort jede Ausführung), `Dismount-DiskImage -ImagePath "<vhdx>"` (Admin; gibt
den Buchstaben frei), danach Datei und Ordner löschen.
**Systemauswirkungen:** zusätzlicher Datenträger in der Datenträgerverwaltung und Laufwerk `W:` im
Explorer; 1 GiB auf `C:` belegt; keine Treiber-, Dienst-, Firewall- oder globalen Einstellungen.

## 4. Zusätzlich nötige Sicherheitstests

Offline (vorhanden, grün): Ablehnung bei falschem Bustyp, Laufwerkstyp, Dateisystem, Label,
Seriennummer, GUID, Übergröße, zu wenig frei, fehlender/fehlerhafter Spezifikation, falschem
Ordnernamen, geänderter Spezifikation (Release), Volume-Tausch zwischen Staging und Start; echtes
`C:` wird abgelehnt; Ausgaben landen nur auf dem Volume. Live (Plan
[WSB19_LIVE_PLAN.md](WSB19_LIVE_PLAN.md)): Abbildung eines VHDX-Ordners in die Sandbox, Standard-
und Stoppfälle auf dem Volume, `volume-fill` (Gast stößt an „Datenträger voll“, `C:` unverändert).
