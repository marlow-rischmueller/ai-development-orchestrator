# Tage in Zeitangaben

`parse_duration` soll auch Tage verstehen.

## Akzeptanzkriterien

1. `"2d"` ergibt 172800 Sekunden; Tage lassen sich kombinieren (`"1d12h"` = 129600).
2. Alle bisherigen Angaben bleiben gültig.
3. Ein Test deckt Tage ab; alle Tests bestehen.
