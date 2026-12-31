---
name: jadwal-sekolah-design
description: Design rules for the SMAN 1 Jepara timetable app (Aplikasi Penjadwalan), especially Step 6 "Jadwal per Jam per Hari". Use when designing or changing any screen of this app, building the Master Grid, Per Kelas or Per Guru views, the cell picker, or reviewing a layout for it. Plain black, white and grey style only.
---

# Jadwal Sekolah: design rules

## Purpose
The app replaces an Excel timetable where the whole school was visible on one sheet. The admin is confident with the data (guru, mapel, kelas, plot) but not with placing it by day, class and time. Every design decision should make the whole schedule easy to see and make mistakes hard to make.

## Key facts about the data
- 33 classes: X.1-X.11, XI.1-XI.11, XII.1-XII.11.
- 5 days (Senin-Jumat), 10 jam per day. Jumat has no jam 9-10.
- Jam times: 07:00, 07:45, 08:30, 09:30, 10:15, 11:00, 12:30, 13:15, 14:00, 14:45 (each 45 minutes, ends 15:30).
- Senin jam 1 is UPACARA for all classes (blocked).
- A cell holds one teacher code (letter + number, e.g. N4). The letter identifies the mapel (A Agama, B PPKn, C B.Indonesia, D B.Inggris, E Matematika, F Fisika, G Biologi, H Kimia, I Sejarah, J Geografi, K Ekonomi, L Sosiologi, M Seni Budaya, N PJOK, Q B.Jawa, R Informatika).
- Each class has a weekly plot quota per teacher. A cell may only be filled while quota remains.
- A teacher cannot be in two classes in the same jam (conflict).

## Visual style
- Black, white and grey only. No accent colors, no colored status chips.
- Font: IBM Plex Sans for UI text, IBM Plex Mono for teacher codes, jam numbers and counters.
- Square corners, 1px grey grid lines (#d4d4d4), 1px black outlines for main containers.
- Primary button: black background, white text. Secondary button: white, 1px black border.
- Top bar: solid black, white text.
- Keep text at 12px or larger, except class headers and times in the grid (10-11px mono).
- Meaning must never depend on color alone. Use fill, hatch, weight and outline.

## Cell states (Master Grid)
| State | Look |
|---|---|
| Filled | White background, black code |
| Empty | Light grey diagonal hatch, grey `+` |
| Conflict | Black background, white bold code |
| Highlighted teacher (hover or search) | Grey #d4d4d4 background, bold |
| Blocked (Upacara, no jam) | Flat grey #e5e5e5, merged across the row, uppercase label |
| Selected | White ring, then thick black ring inside the cell |

Include a small legend under the grid showing all of these.

## Page structure for Step 6
1. Back link "Menu Admin", title "Langkah 6 - Jadwal per Jam per Hari", one line of help text.
2. View tabs: **Per Kelas | Master Grid | Per Guru** (underline for active tab).
3. Toolbar: day tabs (Senin-Jumat), "Cari kode guru" input, "Lompat ke sel kosong" button.
4. Stats strip: Terisi, Kosong, Konflik guru, for the day being viewed.
5. Main area: grid on the left, side panel on the right (about 280px).
6. Footer: step indicator and "Lanjut ke Langkah 7: Jadwal Piket".

## Master Grid rules
- Show **one day at a time**: 10 rows (jam) by 33 columns (classes). Do not put all 5 days in one scroll area.
- Header: a group row (Kelas X, XI, XII) above a class-name row. Class names are written vertically so each column stays about 30px wide.
- Sticky header and sticky left columns (Jam, Mulai) so the user never loses their place when scrolling.
- A thick black line separates the groups X, XI and XII.
- Cells show only the teacher code. The full mapel name appears in the cell picker and as the accessible label.
- Cells are real buttons with a label like "Kelas X.4, Senin jam 3: E8".

## Interactions
- **Hover a teacher code**: all cells with that code light up for the current day.
- **Search by code**: typing a code prefix highlights the matching cells the same way.
- **Click a cell**: opens the side panel for that cell.
- **Conflicts** are detected live per jam and shown as black cells. The panel lists the day's conflicts, and clicking one selects it.
- **Jump to empty**: moves selection to the next empty cell in reading order.

## Cell picker (side panel)
- Title: class, day, jam. Subtitle: start-end time.
- Row "Sekarang": current teacher and mapel, plus a "Kosongkan" button when filled.
- List of teachers that belong to this class's plot, each row: code, mapel, note.
- Notes: `sisa N jam`, `sisa 0 jam` (disabled), `bentrok: X.9` (disabled, shows where the teacher already is), `terpasang` (current, disabled).
- Disabled rows use dark grey text and a not-allowed cursor. Never hide them, because the reason is useful.
- With nothing selected, the panel shows short help and the conflict list instead.

## Other views
- **Per Kelas**: jam by Senin-Jumat for one rombel, as in the current app. Used for careful filling. Show quota table below the grid (Guru, Mapel, Plot/minggu, Terjadwal, Sisa).
- **Per Guru**: jam by Senin-Jumat for one teacher, to check teaching days and free hours. Same cell states, same plain style.

## Language
UI labels stay in Bahasa Indonesia: Terisi, Kosong, Konflik guru, Kosongkan, Sisa, Bentrok, Lanjut, Menu Admin, Cari kode guru.

## Responsive
- Desktop (1280px and wider): grid and side panel side by side.
- Narrow screens: the panel wraps below the grid, and the grid scrolls horizontally inside its own box (sticky left columns stay).

## Do not
- Do not add colors for status, mapel groups or classes.
- Do not use drag and drop as the only way to fill a cell.
- Do not show all five days in one grid.
- Do not let a user pick a teacher who is busy or has no quota left.
- Do not remove "Batalkan Hasil Generate" or the Generate / Aturan Hari & MGMP / Validasi buttons from the Step 6 toolbar when building the real page.

## Suggested build order
1. Master Grid with day tabs and conflict and empty states.
2. Teacher hover highlight and search.
3. Cell picker with quota and busy teachers.
4. Per Guru view.
5. Lock cell, undo and redo, drag and drop (optional extras).
