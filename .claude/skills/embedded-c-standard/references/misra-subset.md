# MISRA-C-Subset des Projekts

> Die Kurzbeschreibungen sind eigene Paraphrasen, kein Regeltext. Der Originaltext ist urheberrechtlich geschützt
> und muss lizenziert werden (MISRA C:2012 bzw. die konsolidierte Ausgabe MISRA C:2023 mit derselben Nummerierung;
> die Nummern gegen die verwendete Ausgabe prüfen). Für lesbare cppcheck-Meldungen den lizenzierten Regeltext als
> Datei in `config/agent-config.json → gates.cppcheck_misra_rules_file` eintragen.
>
> Kategorie: M = Mandatory, R = Required, A = Advisory. Durchsetzung: **C** = Compilerwarnung (-Werror),
> **T** = clang-tidy, **P** = cppcheck MISRA-Addon, **F** = clang-format, **G** = Gate-Skript (arch_check), **R** = Review.

## Direktiven
| Nr. | Kat. | Kurzfassung (Paraphrase) | Durchsetzung |
|---|---|---|---|
| Dir 4.1 | R | Laufzeitfehler (Überlauf, Division durch 0, ungültiger Index) aktiv vermeiden | T (clang-analyzer), Host-Sanitizer, R |
| Dir 4.4 | A | keinen auskommentierten Code stehen lassen | R |
| Dir 4.6 | A | Typedefs mit Größe und Vorzeichen statt Basistypen | R, T (Namensregeln) |
| Dir 4.7 | R | gelieferte Fehlerinformation einer Funktion auswerten | T (bugprone-unused-return-value, cert-err33-c), P |
| Dir 4.8 | A | nie dereferenzierte Strukturen als opake Typen verbergen | R |
| Dir 4.9 | A | Funktion statt funktionsartigem Makro, wo austauschbar | R |
| Dir 4.10 | R | Header gegen Mehrfacheinbindung schützen | P, R |
| Dir 4.11 | R | Gültigkeit von Werten an Bibliotheksfunktionen prüfen | R |
| Dir 4.12 | R | keine dynamische Speicherallokation | G (forbidden_symbols), P |
| Dir 4.14 | R | Werte aus externen Quellen auf Gültigkeit prüfen | R, Unit-Tests der Fehlerpfade |

## Regeln
| Nr. | Kat. | Kurzfassung (Paraphrase) | Durchsetzung |
|---|---|---|---|
| 1.3 | R | kein undefiniertes oder kritisch unspezifiziertes Verhalten | C, T, Host-UBSan |
| 2.1 / 2.2 | R | kein unerreichbarer und kein toter Code | C (-Wunused…), P |
| 2.7 | A | keine unbenutzten Parameter | C (-Wunused-parameter) |
| 3.1 | R | keine Kommentar-Zeichenfolgen innerhalb von Kommentaren | P |
| 7.2 | R | Suffix `U` für vorzeichenlose Ganzzahlkonstanten | P |
| 7.4 | R | Stringliterale nur an Zeiger auf `const char` | C (-Wwrite-strings), P |
| 8.2 | R | Prototypen mit benannten Parametern | C (-Wstrict-prototypes), P |
| 8.4 | R | bei Definition mit externer Bindung ist eine Deklaration sichtbar | C (-Wmissing-prototypes), P |
| 8.7 | A | nur in einer Übersetzungseinheit genutztes → `static` | T (misc-use-internal-linkage, falls verfügbar), P |
| 8.9 | A | Objekt im Block definieren, wenn nur eine Funktion es nutzt | P |
| 8.13 | A | Zeiger auf `const`, wann immer möglich | T (misc-const-correctness), P |
| 9.1 | M | automatische Variablen nicht vor der Zuweisung lesen | C (-Wmaybe-uninitialized), T |
| 10.1 | R | Operanden passenden wesentlichen Typs | P |
| 10.3 | R | keine Zuweisung an schmaleren Typ oder andere Typkategorie | C (-Wconversion), P |
| 10.4 | R | beide Operanden gleicher wesentlicher Typkategorie | C (-Wsign-conversion, teilweise), P |
| 10.8 | R | zusammengesetzte Ausdrücke nicht in andere Kategorie/breiteren Typ casten | P |
| 11.3 | R | keine Casts zwischen Zeigern auf verschiedene Objekttypen | P |
| 11.4 | A | keine Konvertierung Zeiger ↔ Ganzzahl (**vorab genehmigte Abweichung in hal/port, bsp**) | P |
| 11.5 | A | `void*` nicht in Objektzeiger konvertieren | P |
| 11.8 | R | Casts entfernen kein `const`/`volatile` | C (-Wcast-qual), P |
| 12.1 | A | Operatorrangfolge durch Klammern explizit machen | P |
| 12.2 | R | Shift-Weite kleiner als Bitbreite des linken Operanden | T (clang-analyzer), P |
| 13.2 | R | Ergebnis unabhängig von der Auswertungsreihenfolge | C (-Wsequence-point), P |
| 13.5 | R | rechter Operand von `&&`/`||` ohne bleibende Seiteneffekte | P |
| 14.3 | R | keine invarianten Bedingungen (außer bewusster Endlosschleife) | P |
| 14.4 | R | Bedingungen von `if`/Schleifen wesentlich boolesch | P |
| 15.1 | A | kein `goto` | P, G |
| 15.5 | A | ein Ausgang am Funktionsende (im Projekt verbindlich, HIS RETURN ≤ 1) | P |
| 15.6 | R | Rumpf von Schleifen und Verzweigungen immer als Block | F (InsertBraces), T (readability-braces-around-statements), P |
| 15.7 | R | `if … else if` endet mit `else` | P |
| 16.1 / 16.3 / 16.4 | R | wohlgeformtes `switch`, `break` pro Zweig, immer `default` | C (-Wswitch-default, -Wimplicit-fallthrough), P |
| 17.1 | R | kein `<stdarg.h>` | P, G |
| 17.2 | R | keine direkte oder indirekte Rekursion | P, R |
| 17.7 | R | Rückgabewerte nicht-void-Funktionen verwenden | T, P |
| 17.8 | A | Funktionsparameter nicht verändern | P |
| 18.1 | R | Zeigerarithmetik bleibt im selben Array | T (clang-analyzer), Host-ASan, P |
| 18.4 | A | keine `+ - += -=` auf Zeiger; Indexschreibweise nutzen | P |
| 18.8 | R | keine Arrays variabler Länge | C (-Wvla), P |
| 19.2 | A | kein `union` (Ausnahme dokumentiert, z. B. Registerabbild im Vendor-Code) | P |
| 20.7 | R | Makroparameter in Expansion geklammert | T (bugprone-macro-parentheses), P |
| 20.9 | R | Bezeichner in `#if` vorher definiert | C (-Wundef), P |
| 21.3 | R | keine Speicherverwaltung aus `<stdlib.h>` | G, P |
| 21.6 | R | keine Ein-/Ausgabefunktionen der Standardbibliothek | G, P |

## Top-k-Prinzip
Die Top-Liste in CLAUDE.md §3 enthält nur die Regeln, die in diesem Projekt am häufigsten verletzt werden. Kompakte, auf häufige Verstöße zugeschnittene Regelpakete reduzieren Verstöße stärker als lange Regelkataloge im Prompt; die vollständige Prüfung bleibt Aufgabe der Werkzeuge. Pflege: `quality_gates.sh` schreibt die Häufigkeit je Regel nach `.agent/gates/rule_frequency.json`; der Abschlussbericht schlägt Änderungen der Top-Liste vor, ein Mensch entscheidet.
