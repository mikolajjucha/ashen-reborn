"""Lekka telemetria i wskazówki PL dla zwykłej ręcznej gry na L00.

Aktywne wyłącznie gdy record.py widzi RB_MANUAL_L00=1 oraz controls,
campaign_mode i brak verify. Poza trybem ręcznym moduł nie jest w ogóle
importowany, więc zachowanie mostka nie zmienia się.

Pliki w RB_SESSION (wszystko lokalne, bez sieci):
- l00.jsonl: jeden zwarty obiekt JSON na wiersz (t_ns z time.monotonic_ns,
  q, generacja, mapa, pozycja gracza, kamera, trzymane przyciski gry
  z controls.held, stan broni, NPC i ruchome obiekty w pobliżu, ostatnie
  zdarzenia, przerwy próbek, wiek kamery oraz diagnostykę dobicia imp
  (faza, xyz, ID celu, błąd celowania, poziomy dystans, stan ataku
  z UN02; brak danych to null). Zapis co 200 ms oraz przy
  ważnych zmianach przez flagę dirty (co najmniej 50 ms odstępu).
  Segmenty po 2 MB (l00.jsonl.1, .2, ...) bez nadpisywania starszych
  do 64 MiB na sesję, potem stop zapisu z jawnym ostrzeżeniem, żeby
  nie stracić kontekstu znaczników F7. Flush po każdym wierszu.
- l00-hint.txt: atomowo (tmp + os.replace, bez fsync) jedna linia UTF-8
  bez newline:
  <monotonic_ns>|<generation>|<krótki komunikat PL>. UE odczytuje co 0.2 s.
  Pusty komunikat kasuje poprzednią wskazówkę (nowa generacja/mapa/load).

Wskazówki opierają się wyłącznie na campaign_change z campaign.py oraz na
dokładnych tokenach wejść/wyjść konsoli używanych jako dowód w kodzie tras
(Tests/*_route.py, tunnel_proof.py, first_door.py) i w Bridge/coffin.py:
klucz, użycie klucza, drzwi door01, krata door02 (detekcja z gate_route.py:
jeden func_door w 90 u od kotwicy, lift >= 1), deski, łańcuch, skrzynia,
miecz, broń, lina C1, trumna rozbijająca przeszkodę, wejście relay3a,
kopnięcie nieumarłego, dobicie, silny cios i adrenalina (tokeny oraz
klawisze LPM/F/1/E/Shift z kodu tras), drzwi areny, walka, pierwszy
strażnik, liczniki fal 1-4, koniec fal, wyjście, cokół końcowy, drzwi
kryształu oraz autozapis. Komunikaty są własne i krótkie, z następnym
krokiem (E przy zamku/skrzyni, Shift + W przez kratę, 1 na miecz, F na
kopnięcie, zejście do ciała i LPM w dół po strąceniu, przytrzymany LPM
na silny cios); nie kopiujemy tekstu gry.
Każde zdarzenie ogłasza się raz na generację (autozapis co najwyżej
co 10 s i nigdy w 5 s po istotnej podpowiedzi), liczniki fal tylko po
kolei, para wyjścia w dowolnej kolejności. Wyświetlana wskazówka gaśnie
po 20 s (poza pauzą). Sala liny C1 ma dodatkowo wskazówki pozycyjne
odświeżane co 4 s (UE pokazuje hint 5 s, więc przy celu nie znika):
dopóki gracz nie ma miecza tylko skrzynia (E) — także w strefie drzwi
na drodze do skrzyni; po mieczu powrót znad drzwi, podejście do liny,
przy schowanej broni przypomnienie 1, a po wyciągnięciu celowanie
w dolną część ukośnej liny z LPM w zasięgu oraz odsunięcie i czekanie
po przecięciu; equip w sali dopisuje cel na linie. Nie przykrywają
świeższego niż 5 s eventu, a cięcie i rozbicie potwierdza wyłącznie
event Source. Nowa generacja (F9) resetuje pauzę, historię, czasy, dq,
baseline walki, stan broni i odświeżanie pozycyjne. Linie backlogu konsoli
sprzed startu (live=False) tylko resetują stan, nigdy nie ogłaszają.

Bezpieczeństwo: same dane liczbowe i stałe kody (klasyfikatory z RB01,
nazwy przycisków z maski IN01, stałe kody zdarzeń); żadnych surowych
danych binarnych ani wpisywanego przez użytkownika tekstu. Każdy błąd IO
wyłącza dany plik po jednej notce i nigdy nie blokuje gry.
"""

from __future__ import annotations

import json
import math
import os
import re
import time

from levels import NAMES

PERIOD_NS = 200_000_000  # 5 Hz
EVENT_MIN_GAP_NS = 50_000_000
CAM_FRESH_NS = 180_000_000  # jak record.py / campaign.py
SEGMENT_BYTES = 2 * 1024 * 1024
SESSION_BUDGET_BYTES = 64 * 1024 * 1024
AUTOSAVE_COOLDOWN_NS = 10_000_000_000
MAJOR_HINT_GRACE_NS = 5_000_000_000
HINT_TTL_NS = 20_000_000_000
POS_REFRESH_NS = 4_000_000_000  # UE pokazuje hint 5 s: odświeżaj szybciej
_KICK_INIT = -10 ** 10  # jak channel.Stream.kick na starcie
NEAR_NPC_R = 2000.0
NEAR_MOVING_R = 1200.0
MAX_LIST = 8
MAX_EVENTS = 8
GAP_Q_JUMP = 1  # dq > 1 między kolejnymi próbkami to przerwa
GAP_DT_NS = 1_000_000_000
UINT32_MASK = 0xFFFFFFFF
UINT32_HALF = 0x80000000

GUARD_CLASSES = {"npc_necro_guard", "npc_necro_guard_bow"}
MOVING_CLASSES = {"prop_dynamic", "prop_physics", "prop_ragdoll",
                  "func_door", "func_door_rotating"}

# Krata door02 wg Tests/gate_route.py.
GATE_XY = (-648.0, -2693.0)
GATE_Z = 352.0
GATE_RADIUS = 90.0
GATE_LIFTED = 1.0
GRATE_PLAYER_R = 1500.0

# Sala liny C1 wg Tests/rope_route.py i Tests/undead_route.py. Podejście
# APPROACH, dolne punkty celowania AIM_POINTS, korytarz CENTERLINE.
ROPE_APPROACH_XY = (1340.0, -2040.0)
ROPE_AT_R = 60.0
ROPE_NEAR_R = 170.0
ROPE_AIM_POINTS = (
    (1297.0, -1997.0, 197.0),
    (1312.0, -1997.0, 229.0),
    (1328.0, -1996.0, 262.0),
)
ROPE_CUT_RANGE = 95.0  # skutecznie ~67 u od oka na APPROACH + zapas
ROPE_DOORS_XY = (1408.0, -1820.0)
ROPE_DOORS_R = 160.0
ROPE_DOORS_MIN_Y = -1950.0
ROPE_EYE_Z = 70.0
ROPE_NEAR_MSG = "Podejdź do ukośnej liny przy ścianie."
ROPE_AIM_MSG = "Celuj w dolny odcinek liny i kliknij LPM."
ROPE_BACK_MSG = "Nie przejdziesz bez przecięcia. Wróć do liny w stronę skrzyni."
ROPE_WAIT_MSG = "Odsuń się i czekaj, aż trumna rozbije przejście."
ROPE_SWORD_MSG = "Najpierw weź miecz ze skrzyni (E)."
ROPE_EQUIP_MSG = "Wyciągnij miecz: 1."
EQUIP_MSG = "Broń wyciągnięta."
EQUIP_ROPE_MSG = "Broń wyciągnięta. Celuj w dolną część ukośnej liny (LPM)."

EV_RE = re.compile(r"^EV_[A-Z_]{1,20}$")


def _in_re(token: bytes) -> re.Pattern:
    # Linie Source: "input <caller>: <token>"; caller bywa pusty.
    return re.compile(rb"^input\s+[^:]*:\s*" + token + rb"$")


# (klucz, dopasowanie, komunikat). Linie dokładne jak w kodzie tras.
EXACT_HINTS = (
    ("key", b"input : mm_player_inputs.ObjectiveDone(l00_obj_orb)",
     "Klucz zebrany. Wyceluj w środek zamka i naciśnij E."),
    ("keyuse", b"input Key: Key.rotating.Kill()", "Klucz użyty."),
    ("door01", b"input socle_start.combine.relay: "
               b"mm_player_inputs.ObjectiveDone(l00_obj_combine)",
     "Drzwi otwarte."),
    ("planks", b"input : tuto_physics.break.clip.Kill()", "Deski rozbite."),
    ("chain", b"input : r3.ropeA.2.Break()", "Łańcuch zerwany."),
    ("equip", b"input mm_player_inputs: SwordEquiped.SetValue(1)",
     EQUIP_MSG),
    ("sheath", b"input mm_player_inputs: SwordEquiped.SetValue(0)",
     "Broń schowana."),
    ("rope", b"input tuto_cut_rope.ropeC1: "
             b"tuto_inventory.game_text6b.relay.Trigger()",
     "Lina przecięta. Odsuń się i czekaj."),
    ("coffin", b"input : tuto_cut_rope.func_breakable.Break()",
     "Trumna rozbiła przeszkodę."),
    ("impale", b"input canFinish: "
             b"tuto_GroundImpale.game_textb.relay.Trigger()",
     "Dobity na ziemi."),
)
TOKEN_HINTS = (
    # Oryginalna podpowiedź l00_hint_we i jej druga część po rzuceniu.
    ("vision", _in_re(rb"tuto_wizard_eye\.relay\.Trigger\(\)"),
     "Ciemno? Kółkiem wskaż Mroczną wizję, LPM wybiera, drugi LPM rzuca czar."),
    ("vision_on", _in_re(rb"tuto_wizard_eye\.game_text1b\.relay\.Trigger\(\)"),
     "Mroczna wizja działa pół minuty. Kolejny LPM ją wyłącza."),
    ("chest", _in_re(rb"tuto_inventory\.game_text2a\.relay\.Trigger\(\)"),
     "Skrzynia otwarta. Weź miecz (E)."),
    ("sword", _in_re(rb"tuto_inventory\.game_text2b\.relay\.Trigger\(\)"),
     "Miecz zdobyty. Wyciągnij: 1, potem przetnij ukośną linę (LPM)."),
    ("relay3a", _in_re(rb"tuto_kick_undead\.game_text3a\.relay\.Trigger\(\)"),
     "Nieumarły przed Tobą. Kopnij F."),
    ("kick", _in_re(rb"tuto_kick_undead\.game_text3b\.relay\.Trigger\(\)"),
     "Nieumarły strącony. Zejdź do ciała, wyceluj w dół i przytrzymaj LPM."),
    ("slash", _in_re(rb"tuto_BigSlash\.game_texta\.relay\.Trigger\(\)"),
     "Silny cios: przytrzymaj LPM."),
    ("slash_done", _in_re(rb"tuto_BigSlash\.game_textb\.relay\.Trigger\(\)"),
     "Silne ciosy zaliczone."),
    ("adrenaline", _in_re(rb"tuto_Adrenaline\.game_textb\.relay\.Trigger\(\)"),
     "Adrenalina gotowa."),
    ("autosave", _in_re(rb"logic_autosave\.Save\(\)"), "Autozapis."),
    ("arena_door", _in_re(rb"door05\.door\.Open\(\)"),
     "Arena: drzwi otwarte."),
    ("arena_fight", _in_re(rb"PlayerEnterCombatArea\.SetValue\(1\)"),
     "Arena: walka."),
    ("guard1", _in_re(rb"tuto_fight\.npc_guard_first_blood\.01\.IsDead"
                      rb"\.SetValue\(1\)"),
     "Pierwszy strażnik padł."),
    ("waves_done", _in_re(rb"tuto_fight\.PhenrigInDaPlace\.relay\.Trigger\(\)"),
     "Fale odparte."),
    ("exit_door", _in_re(rb"door06\.door\.Open\(\)"), "Wyjście otwarte."),
    ("exit_skill", _in_re(rb"Give1SkillPoint\.Trigger\(\)"), ""),
    ("exit_phenrig", _in_re(rb"npc_Phenrig\.template\.relay\.Trigger\(\)"), ""),
    ("socle_end", _in_re(rb"socle_end\.combine\.Open\(\)"), "Cokół końcowy."),
    ("crystal_door", _in_re(rb"door04\.door\.Open\(\)"),
     "Drzwi do kryształu otwarte."),
)
CASE_RE = re.compile(
    rb"^input\s+[^:]*:\s+tuto_fight\.npc_guard\.DeadCounterBis\.Cases"
    rb"\.InValue\(([1-4])\)$")
EXIT_DONE_MSG = "Arena opuszczona."
GRATE_MSG = "Krata w górze. Biegnij: Shift + W."

# campaign_change z campaign.console_input jako drugie źródło tych samych
# zdarzeń ( deduplikacja przez raz-na-generację).
CHANGE_HINTS = {
    "key-collected": ("key", "Klucz zebrany. Wyceluj w środek zamka i naciśnij E."),
    "chest-sword-picked-up": (
        "sword", "Miecz zdobyty. Wyciągnij: 1, potem przetnij ukośną linę (LPM)."),
    "weapon-equipped": ("equip", EQUIP_MSG),
    "weapon-sheathed": ("sheath", "Broń schowana."),
    "chain-broken": ("chain", "Łańcuch zerwany."),
    "coffin-rope-cut": ("rope", "Lina przecięta. Odsuń się i czekaj."),
}

for _key, _msg in ([(k, m) for k, _, m in EXACT_HINTS]
                   + [(k, m) for k, _, m in TOKEN_HINTS if m]
                   + [("exit_done", EXIT_DONE_MSG), ("grate", GRATE_MSG),
                     ("rope_near", ROPE_NEAR_MSG), ("rope_aim", ROPE_AIM_MSG),
                     ("rope_back", ROPE_BACK_MSG), ("rope_wait", ROPE_WAIT_MSG),
                     ("rope_sword", ROPE_SWORD_MSG),
                     ("rope_equip", ROPE_EQUIP_MSG),
                     ("equip_rope", EQUIP_ROPE_MSG)]):
    if not _msg or "|" in _msg or "\n" in _msg or len(_msg) > 80:
        raise ValueError(f"bad hint message: {_key!r}")
del _key, _msg


def _num(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _vec3(value):
    try:
        items = list(value)
    except TypeError:
        return None
    if len(items) != 3:
        return None
    nums = [_num(v) for v in items]
    return nums if all(v is not None for v in nums) else None


def _round1(vec):
    return [round(v, 1) for v in vec]


class ManualL00:
    """Telemetria JSONL i wskazówki dla ręcznej gry na L00."""

    def __init__(self, session) -> None:
        self.dir = str(session)
        self.jsonl = os.path.join(self.dir, "l00.jsonl")
        self.hint = os.path.join(self.dir, "l00-hint.txt")
        self.hint_tmp = os.path.join(self.dir, "l00-hint.tmp")
        self._file = None
        self._seg_index = 0
        self._seg_bytes = 0
        self._budget_counted = False
        self._jsonl_off = False
        self._hint_off = False
        self._noted = set()
        self._gen = None
        self._map = None
        self._seen = set()
        self._wave_last = 0
        self._exit_parts = set()
        self._grate_done = False
        self._autosave_at = 0
        self._events = []
        self._dirty = False
        self._paused = False
        self._last_write = 0
        self._written_q = None
        self._prev_q = None
        self._prev_t = None
        self._kick_at = _KICK_INIT
        self._attack_at = -1
        self._block = None
        self._last_major_at = 0
        self._last_event_at = 0
        self._hint_live = False
        self._hint_at = 0
        self._pos_last = {}
        self._equipped = None
        self._last_player = None

    # --- pomocnicze ---

    def _note(self, key, text):
        if key in self._noted:
            return
        self._noted.add(key)
        print(f"MANUAL_L00 {text}", flush=True)

    def _sync_gen(self, gen, map_id, now_ns):
        if gen == self._gen and map_id == self._map:
            return
        self._gen = gen
        self._map = map_id
        self._seen.clear()
        self._wave_last = 0
        self._exit_parts.clear()
        self._grate_done = False
        self._prev_q = None
        self._prev_t = None
        self._kick_at = _KICK_INIT
        self._attack_at = -1
        self._block = None
        self._paused = False
        self._events.clear()
        self._dirty = False
        self._last_write = 0
        self._written_q = None
        self._last_major_at = 0
        self._last_event_at = 0
        self._pos_last.clear()
        self._equipped = None
        self._last_player = None
        # Nowa generacja/mapa kasuje starą wskazówkę.
        self._write_hint(now_ns, gen, "")

    def _event(self, now_ns, kind, key):
        self._events.append([now_ns, kind, key])
        del self._events[:-MAX_EVENTS]
        self._dirty = True

    def _fire(self, key, msg, now_ns, gen):
        if key in self._seen:
            return False
        self._seen.add(key)
        if key != "autosave":
            self._last_major_at = now_ns
            self._last_event_at = now_ns
        self._event(now_ns, "hint", key)
        self._write_hint(now_ns, gen, msg)
        return True

    def _fire_pos(self, key, msg, now_ns, gen):
        # Wskazówka pozycyjna: odświeżanie zamiast raz-na-generację, żeby
        # nie znikała przy celu (UE pokazuje hint 5 s); też jest istotna
        # dla autozapisu.
        last = self._pos_last.get(key)
        if last is not None and now_ns - last < POS_REFRESH_NS:
            return False
        self._pos_last[key] = now_ns
        self._last_major_at = now_ns
        self._event(now_ns, "hint", key)
        self._write_hint(now_ns, gen, msg)
        return True

    def _write_hint(self, now_ns, gen, msg):
        if self._hint_off:
            return
        try:
            gen_out = gen if isinstance(gen, int) and gen >= 0 else 0
            data = f"{int(now_ns)}|{gen_out}|{msg}".encode("utf-8")
            with open(self.hint_tmp, "wb") as handle:
                handle.write(data)
            os.replace(self.hint_tmp, self.hint)
            self._hint_live = bool(msg)
            self._hint_at = int(now_ns)
        except OSError as exc:
            self._hint_off = True
            self._hint_live = False
            self._note("hint", f"hint off: {type(exc).__name__}")

    def _prime_budget(self):
        # Sesja jest unikalna, ale policz zastane segmenty na wypadek
        # restartu mostka w tym samym katalogu; starszych nie ruszamy.
        if self._budget_counted:
            return
        self._budget_counted = True
        try:
            names = os.listdir(self.dir)
        except OSError:
            return
        total = 0
        for name in names:
            path = None
            if name == "l00.jsonl":
                path = self.jsonl
            elif name.startswith("l00.jsonl."):
                suffix = name[len("l00.jsonl."):]
                if suffix.isdigit():
                    self._seg_index = max(self._seg_index, int(suffix))
                    path = os.path.join(self.dir, name)
            if path is not None:
                try:
                    total += os.path.getsize(path)
                except OSError:
                    pass
        self._seg_bytes = total

    def _write_record(self, record):
        if self._jsonl_off:
            return
        try:
            if self._file is None:
                self._prime_budget()
                self._file = open(self.jsonl, "a", encoding="utf-8")
            elif self._file.tell() > SEGMENT_BYTES:
                self._file.close()
                self._file = None
                self._seg_bytes += os.path.getsize(self.jsonl)
                if self._seg_bytes > SESSION_BUDGET_BYTES:
                    self._jsonl_off = True
                    self._note(
                        "budget",
                        f"telemetry budget {SESSION_BUDGET_BYTES // (1024 * 1024)}MiB "
                        f"exceeded, writes stopped, F7 context kept "
                        f"in {self._seg_index + 1} segments")
                    return
                self._seg_index += 1
                os.replace(self.jsonl, f"{self.jsonl}.{self._seg_index}")
                self._file = open(self.jsonl, "w", encoding="utf-8")
            self._file.write(json.dumps(record, ensure_ascii=True,
                                        separators=(",", ":")) + "\n")
            self._file.flush()
        except OSError as exc:
            self._jsonl_off = True
            try:
                if self._file is not None:
                    self._file.close()
            except OSError:
                pass
            self._file = None
            self._note("jsonl", f"telemetry off: {type(exc).__name__}")

    # --- wejścia z record.py ---

    def console(self, line, change, campaign, live):
        """Jedna linia console.log; live=False tylko resetuje stan."""
        if not isinstance(line, (bytes, bytearray)):
            return
        raw = bytes(line).removesuffix(b"\n").removesuffix(b"\r")
        gen = getattr(campaign, "generation", None)
        map_id = getattr(campaign, "map_id", None)
        now_ns = time.monotonic_ns()
        if raw.startswith(b"Loading game from SAVE"):
            self._sync_gen(gen, map_id, now_ns)
            self._seen.clear()
            self._wave_last = 0
            self._exit_parts.clear()
            self._grate_done = False
            self._kick_at = _KICK_INIT
            self._attack_at = -1
            self._block = None
            self._last_major_at = 0
            self._last_event_at = 0
            self._pos_last.clear()
            self._equipped = None
            self._last_player = None
            self._write_hint(now_ns, gen if isinstance(gen, int) else 0, "")
            return
        if raw.startswith(b"Spawn Server "):
            self._sync_gen(gen, map_id, now_ns)
            return
        self._sync_gen(gen, map_id, now_ns)
        if live and map_id:
            # Telemetria i pozostałe wskazówki są tylko dla L00.
            text = raw.strip()
            for key, pattern, _ in TOKEN_HINTS:
                if key == "autosave" and pattern.fullmatch(text):
                    name = NAMES[map_id]
                    if self._fire(key, f"Autozapis {name}.", now_ns, gen):
                        print(f"MANUAL_L00 {name} autosave", flush=True)
                        self._seen.discard(key)
                    return
        if not live or map_id != 0:
            return
        if b" paused the game" in raw:
            if not self._paused:
                self._paused = True
                self._event(now_ns, "pause", "paused")
            return
        if b" unpaused the game" in raw:
            if self._paused:
                self._paused = False
                self._event(now_ns, "pause", "playing")
            return
        if raw.startswith(b"EV_"):
            name = raw.split()[0].decode("ascii", errors="replace")
            key = name if EV_RE.fullmatch(name) else "EV_OTHER"
            self._event(now_ns, "ev", key)
            return
        if isinstance(change, str) and change in CHANGE_HINTS:
            key, msg = CHANGE_HINTS[change]
            if change == "weapon-equipped":
                self._equipped = True
                msg = self._equip_msg()
            elif change == "weapon-sheathed":
                self._equipped = False
            self._event(now_ns, "campaign", change)
            self._fire(key, msg, now_ns, gen)
        text = raw.strip()
        for key, exact, msg in EXACT_HINTS:
            if text == exact:
                if key == "equip":
                    self._equipped = True
                    msg = self._equip_msg()
                elif key == "sheath":
                    self._equipped = False
                self._fire(key, msg, now_ns, gen)
                return
        for key, pattern, msg in TOKEN_HINTS:
            if key in ("exit_skill", "exit_phenrig"):
                if pattern.fullmatch(text):
                    self._exit_parts.add(key)
                    if (self._exit_parts == {"exit_skill", "exit_phenrig"}
                            and "exit_done" not in self._seen):
                        self._fire("exit_done", EXIT_DONE_MSG, now_ns, gen)
                continue
            if key == "autosave":
                if pattern.fullmatch(text):
                    if now_ns - self._last_major_at < MAJOR_HINT_GRACE_NS:
                        self._event(now_ns, "hint", "autosave_deferred")
                    elif now_ns - self._autosave_at >= AUTOSAVE_COOLDOWN_NS:
                        self._autosave_at = now_ns
                        self._fire("autosave", msg, now_ns, gen)
                        # Powtarzalne: zdejmij z seen, pilnuje cooldown.
                        self._seen.discard("autosave")
                    else:
                        self._event(now_ns, "hint", "autosave_skipped")
                continue
            if msg and pattern.fullmatch(text):
                self._fire(key, msg, now_ns, gen)
                return
        match = CASE_RE.fullmatch(text)
        if match:
            num = int(match.group(1))
            if num == self._wave_last + 1:
                self._wave_last = num
                self._fire(f"wave{num}", f"Arena: {num}/4.", now_ns, gen)

    def sample(self, t_ns, q, ms, objects, magic, view, campaign, held,
               button_names):
        """Jedna próbka RB01; zapis co 200 ms i przy ważnych zmianach."""
        gen = getattr(campaign, "generation", None)
        map_id = getattr(campaign, "map_id", None)
        self._sync_gen(gen, map_id, t_ns)
        if map_id != 0 or magic != b"RB01" or not isinstance(objects, dict):
            return
        if not isinstance(q, int) or not 0 <= q <= UINT32_MASK:
            return
        if not isinstance(t_ns, int) or t_ns <= 0:
            return
        self._last_player = self._player_pos(objects)
        # Przerwy próbek: skok q albo długa cisza.
        if self._prev_q is not None and self._prev_t is not None:
            delta = (q - self._prev_q) & UINT32_MASK
            if delta == 0 or delta >= UINT32_HALF:
                self._prev_q, self._prev_t = q, t_ns
            else:
                if delta > GAP_Q_JUMP:
                    self._event(t_ns, "gap", f"q+{delta}")
                if t_ns - self._prev_t > GAP_DT_NS:
                    self._event(t_ns, "gap",
                                f"dt{(t_ns - self._prev_t) // 1_000_000}ms")
                self._prev_q, self._prev_t = q, t_ns
        else:
            self._prev_q, self._prev_t = q, t_ns
        # Stan walki ze wspólnego Stream (ten sam, który napędza AR03).
        stream = getattr(campaign, "stream", None)
        kick = getattr(stream, "kick", None)
        attack = getattr(stream, "attack", None)
        block = getattr(stream, "block", None)
        if isinstance(kick, int):
            if kick > self._kick_at:
                self._event(t_ns, "combat", "kick")
            self._kick_at = kick
        if isinstance(attack, int):
            if attack > self._attack_at:
                self._event(t_ns, "combat", "attack")
            self._attack_at = attack
        if isinstance(block, bool):
            if self._block is not None and block != self._block:
                self._event(t_ns, "combat", "block" if block else "free")
            self._block = block
        # Krata door02: jeden func_door w promieniu kotwicy, lift >= 1.
        if not self._grate_done:
            self._check_grate(t_ns, gen, objects)
        if not self._paused:
            self._check_rope_room(t_ns, gen, objects, campaign)
            if (self._hint_live
                    and t_ns - self._hint_at > HINT_TTL_NS):
                self._write_hint(t_ns, gen, "")
                self._event(t_ns, "hint", "expired")
        due = t_ns - self._last_write >= PERIOD_NS
        if not due and not (self._dirty
                            and t_ns - self._last_write >= EVENT_MIN_GAP_NS):
            return
        record = self._record(t_ns, q, ms, gen, objects, view, campaign,
                              held, button_names)
        self._dirty = False
        if record is None:
            return
        self._last_write = t_ns
        self._written_q = q
        self._write_record(record)

    # --- budowa rekordu ---

    def _player_pos(self, objects):
        try:
            entry = objects.get(1)
        except (AttributeError, TypeError):
            return None
        if not isinstance(entry, (tuple, list)) or len(entry) < 3:
            return None
        return _vec3(entry[2])

    def _check_grate(self, t_ns, gen, objects):
        player = self._player_pos(objects)
        if player is None:
            return
        if math.dist(player[:2], GATE_XY) > GRATE_PLAYER_R:
            return
        hits = 0
        lift = None
        try:
            items = list(objects.items())
        except (AttributeError, TypeError):
            return
        for key, entry in items:
            try:
                if (not isinstance(entry, (tuple, list)) or len(entry) < 3
                        or entry[1] != "func_door"):
                    continue
                pos = _vec3(entry[2])
            except (TypeError, IndexError):
                continue
            if pos is None:
                continue
            if math.dist(pos[:2], GATE_XY) > GATE_RADIUS:
                continue
            hits += 1
            lift = pos[2] - GATE_Z
            if hits > 1:
                return
        if hits == 1 and lift is not None and lift >= GATE_LIFTED:
            self._grate_done = True
            self._fire("grate", GRATE_MSG, t_ns, gen)

    def _check_rope_room(self, t_ns, gen, objects, campaign):
        # Pomoc w sali liny C1. Potwierdzenia cięcia/rozbicia pochodzą
        # wyłącznie z eventów Source (seen); pozycja tylko dobiera treść.
        # Tania: kilka odległości na próbkę, zero wpływu na wejście.
        saved = getattr(campaign, "saved", None)
        if saved:
            self._seen |= saved.seen()
        if "coffin" in self._seen:
            return
        if t_ns - self._last_event_at < MAJOR_HINT_GRACE_NS:
            return
        player = self._player_pos(objects)
        if player is None:
            return
        rope_cut = "rope" in self._seen
        has_sword = ("sword" in self._seen
                     or bool(getattr(campaign, "weapon_equipped", False)))
        dist_door = math.dist(player[:2], ROPE_DOORS_XY)
        at_doors = dist_door <= ROPE_DOORS_R and player[1] > ROPE_DOORS_MIN_Y
        dist_approach = math.dist(player[:2], ROPE_APPROACH_XY)
        near = dist_approach <= ROPE_NEAR_R
        if rope_cut:
            if at_doors or near:
                self._fire_pos("rope_wait", ROPE_WAIT_MSG, t_ns, gen)
            return
        if not has_sword:
            # Droga do skrzyni prowadzi przez strefę drzwi: zanim ma miecz
            # tylko wskazówka skrzyni, żeby "wróć" nie zjadł cooldownu.
            if at_doors or near:
                self._fire_pos("rope_sword", ROPE_SWORD_MSG, t_ns, gen)
            return
        if at_doors:
            self._fire_pos("rope_back", ROPE_BACK_MSG, t_ns, gen)
            return
        if not near:
            return
        if dist_approach > ROPE_AT_R:
            self._fire_pos("rope_near", ROPE_NEAR_MSG, t_ns, gen)
            return
        drawn = (self._equipped if self._equipped is not None
                 else bool(getattr(campaign, "weapon_equipped", False)))
        if not drawn:
            self._fire_pos("rope_equip", ROPE_EQUIP_MSG, t_ns, gen)
            return
        eye = (player[0], player[1], player[2] + ROPE_EYE_Z)
        reach = min(math.dist(eye, aim) for aim in ROPE_AIM_POINTS)
        if reach <= ROPE_CUT_RANGE:
            self._fire_pos("rope_aim", ROPE_AIM_MSG, t_ns, gen)
        else:
            self._fire_pos("rope_near", ROPE_NEAR_MSG, t_ns, gen)

    def _in_rope_room(self, player):
        return (math.dist(player[:2], ROPE_APPROACH_XY) <= ROPE_NEAR_R
                or (math.dist(player[:2], ROPE_DOORS_XY) <= ROPE_DOORS_R
                    and player[1] > ROPE_DOORS_MIN_Y))

    def _equip_msg(self):
        # Po wyciągnięciu w sali liny (po zdobyciu, przed cięciem) nie
        # kasuj celu: dopisz dolną część ukośnej liny przy ścianie (LPM).
        player = self._last_player
        if ("rope" not in self._seen and player is not None
                and self._in_rope_room(player)):
            return EQUIP_ROPE_MSG
        return EQUIP_MSG

    def _impale_block(self, t_ns, player, view, cam_age, names, campaign):
        # Diagnostyka dobicia ze stanu UN02 (undead.impale_state): faza,
        # xyz celu, ID, błąd celowania, poziomy dystans i stan ataku.
        # Błąd celowania to tylko diagnostyka: faza 3 pochodzi wyłącznie
        # z eventów Source, nigdy z wycelowania. Brak danych = None.
        undead = getattr(campaign, "undead", None)
        state = getattr(undead, "impale_state", None)
        if (player is None or not isinstance(state, (tuple, list))
                or len(state) != 8):
            return None
        phase, tid, tserial, tx, ty, tz, tyaw, tkind = state
        if (type(phase) is not int or phase not in (1, 2, 3)
                or type(tid) is not int or type(tserial) is not int
                or not isinstance(tkind, str)):
            return None
        xyz = [_num(tx), _num(ty), _num(tz)]
        yaw = _num(tyaw)
        if any(v is None for v in xyz) or yaw is None:
            return None
        dist = round(math.dist(player[:2], xyz[:2]), 1)
        aim = None
        if (isinstance(view, (tuple, list)) and len(view) == 2
                and cam_age is not None and cam_age <= CAM_FRESH_NS):
            try:
                vv = [float(v) for v in view[1]]
            except (TypeError, ValueError):
                vv = []
            if len(vv) == 6 and all(math.isfinite(v) for v in vv):
                horiz = max(1.0, math.dist(player[:2], xyz[:2]))
                yaw_tgt = math.degrees(math.atan2(xyz[1] - player[1],
                                                  xyz[0] - player[0]))
                yaw_err = (yaw_tgt - vv[4] + 180.0) % 360.0 - 180.0
                pitch_tgt = math.degrees(math.atan2(vv[2] - (xyz[2] + 8.0),
                                                    horiz))
                aim = {"yaw_err": round(yaw_err, 1),
                       "pitch_err": round(pitch_tgt - vv[3], 1)}
        stream = getattr(campaign, "stream", None)
        atk = getattr(stream, "attack", None)
        age = None
        if isinstance(atk, int) and not isinstance(atk, bool) and t_ns >= atk:
            age = round((t_ns - atk) / 1_000_000, 1)
        return {"phase": phase, "xyz": [round(v, 1) for v in xyz],
                "yaw": round(yaw, 1), "id": tid, "serial": tserial,
                "kind": tkind, "dist": dist, "aim": aim,
                "attack": {"lmb": "mouse1" in names, "age_ms": age}}

    def _nearby(self, objects, player):
        npcs = []
        moving = []
        try:
            items = list(objects.items())
        except (AttributeError, TypeError):
            return npcs, moving
        for key, entry in items:
            try:
                if (not isinstance(entry, (tuple, list)) or len(entry) < 3
                        or key == 1):
                    continue
                cls = entry[1]
                if not isinstance(cls, str):
                    continue
                pos = _vec3(entry[2])
            except (TypeError, IndexError):
                continue
            if pos is None:
                continue
            dist = math.dist(pos, player)
            if not math.isfinite(dist):
                continue
            if cls in GUARD_CLASSES or cls.startswith("npc_"):
                if dist <= NEAR_NPC_R and isinstance(key, int):
                    npcs.append((dist, key, cls))
            elif cls in MOVING_CLASSES and isinstance(key, int):
                if dist <= NEAR_MOVING_R:
                    moving.append((dist, key, cls))
        npcs.sort(key=lambda row: (row[0], row[1]))
        moving.sort(key=lambda row: (row[0], row[1]))
        pack = lambda rows: [[eid, cls, round(d, 1)]
                             for d, eid, cls in rows[:MAX_LIST]]
        return pack(npcs), pack(moving)

    def _record(self, t_ns, q, ms, gen, objects, view, campaign, held,
                button_names):
        player = self._player_pos(objects)
        cam = None
        cam_age = None
        if (isinstance(view, (tuple, list)) and len(view) == 2
                and isinstance(view[0], int)):
            age = t_ns - view[0]
            if 0 <= age <= 10 * CAM_FRESH_NS:
                cam_age = age
            try:
                vals = [float(v) for v in view[1]]
            except (TypeError, ValueError):
                vals = []
            if (len(vals) == 6 and all(math.isfinite(v) for v in vals)
                    and cam_age is not None and cam_age <= CAM_FRESH_NS):
                cam = _round1(vals)
        names = []
        if isinstance(held, int) and held >= 0:
            try:
                count = min(32, len(button_names))
            except TypeError:
                count = 0
            for idx in range(count):
                if (held >> idx) & 1:
                    try:
                        raw = button_names[idx]
                    except (TypeError, IndexError):
                        continue
                    if isinstance(raw, bool):
                        continue
                    if isinstance(raw, int):
                        names.append(f"mouse{raw}")
                    elif isinstance(raw, str) and raw:
                        names.append(raw)
        npc_rows, moving_rows = ([], [])
        if player is not None:
            npc_rows, moving_rows = self._nearby(objects, player)
        equipped = getattr(campaign, "weapon_equipped", None)
        unarmed = getattr(campaign, "unarmed_start", None)
        if self._written_q is None:
            dq = 0
        else:
            dq = (q - self._written_q) & UINT32_MASK
            if dq >= UINT32_HALF:
                dq = 0
        return {
            "t_ns": t_ns,
            "q": q,
            "ms": ms if isinstance(ms, int) else 0,
            "gen": gen if isinstance(gen, int) else 0,
            "map": "L00",
            "player": _round1(player) if player is not None else None,
            "cam": cam,
            "cam_age_ns": cam_age,
            "held": names,
            "weapon": {"equipped": bool(equipped),
                       "unarmed_start": bool(unarmed)},
            "npc": npc_rows,
            "moving": moving_rows,
            "ev": [list(row) for row in self._events],
            "imp": self._impale_block(t_ns, player, view, cam_age, names,
                                        campaign),
            "dq": dq,
            "dt_ms": round((t_ns - self._last_write) / 1_000_000, 1)
            if self._last_write else 0.0,
            "paused": self._paused,
        }
