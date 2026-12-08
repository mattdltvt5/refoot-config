"""Pure-function unit tests for highlights_common.py.

No network calls, no API keys, no file writes — runs in the pre-commit hook.

Invariants covered:
  1.  _normalize: NFKD drops combining marks (diacritics stripped)
  2.  team_tokens: TEAM_TITLE_ALIASES override path replaces _auto_tokens entirely
  3.  is_highlight_title: blocklist always wins over allowlist
  4.  Nott'm Forest apostrophe (U+0027) alias present and survives normalisation
  6.  Aston Villa bare "Villa" token present (regression for commit ee41769)
 15.  require_allowlist=False (bypass) skips allowlist but never the blocklist
"""

from highlights_common import (
    TEAM_TITLE_ALIASES,
    _auto_tokens,
    _leading_alias_word,
    _normalize,
    _team_word_index,
    is_highlight_title,
    team_tokens,
    title_has_token,
)


# ── Invariant 1: _normalize diacritic stripping ──────────────────────────────

def test_normalize_strips_acute_accent():
    """NFKD dropping Mn (combining marks) removes acute accent from é."""
    assert _normalize("Atlético") == "atletico"


def test_normalize_strips_umlaut():
    """NFKD dropping Mn removes umlaut from ü."""
    assert _normalize("Bayern München") == "bayern munchen"


def test_normalize_strips_cedilla_ligature():
    """NFKD dropping Mn removes cedilla from ç."""
    assert _normalize("Barça") == "barca"


def test_normalize_casefolds():
    """_normalize casefolding converts uppercase to lowercase."""
    assert _normalize("Arsenal FC") == "arsenal fc"


def test_normalize_preserves_apostrophe():
    """Apostrophe U+0027 is not a combining mark (category Po) — must survive."""
    assert _normalize("Nott'm Forest") == "nott'm forest"


# ── Invariant 2: team_tokens alias override ───────────────────────────────────

def test_team_tokens_override_path_used_for_registered_team():
    """team_tokens returns exactly the normalised TEAM_TITLE_ALIASES list."""
    tokens = team_tokens("FC Barcelona", "Barcelona")
    expected = [_normalize(a) for a in TEAM_TITLE_ALIASES["FC Barcelona"]]
    assert tokens == expected


def test_team_tokens_contains_short_form_for_barcelona():
    """FC Barcelona alias includes the bare 'barcelona' short form."""
    tokens = team_tokens("FC Barcelona", "Barcelona")
    assert "barcelona" in tokens


def test_team_tokens_unregistered_uses_auto_derivation():
    """A team not in TEAM_TITLE_ALIASES falls through to _auto_tokens."""
    tokens = team_tokens("Hypothetical United FC", "Hypothetical United")
    # The base name must appear in some normalised form
    assert any("hypothetical" in t for t in tokens)


# ── Invariant 3: blocklist beats allowlist ────────────────────────────────────

def test_blocklist_rejects_before_allowlist():
    """A title containing a blocklist term is rejected even when it also has an allowlist term.

    "press conference" is in TITLE_BLOCKLIST; "highlights" is in TITLE_ALLOWLIST.
    Blocklist is evaluated first — the allowlist match must not rescue the video.
    """
    result = is_highlight_title("Arsenal vs Chelsea Highlights | Press Conference")
    assert result is False, (
        "blocklist term 'press conference' must win over allowlist term 'highlights'"
    )


def test_clean_highlight_title_accepted():
    """A title with an allowlist term and no blocklist term is accepted."""
    assert is_highlight_title("Arsenal vs Chelsea | Match Highlights") is True


def test_title_with_no_allowlist_term_rejected():
    """A title with no allowlist term is rejected by default (require_allowlist=True)."""
    assert is_highlight_title("Arsenal vs Chelsea 2-1") is False


# ── Invariant 15: bypass (require_allowlist=False) ───────────────────────────

def test_require_allowlist_false_skips_allowlist_check():
    """require_allowlist=False (tier 1c/1d/4 bypass) accepts a no-keyword title."""
    # Scoreline-only title: no blocklist term, no allowlist term.
    # With bypass: allowlist skipped → accepted.
    assert is_highlight_title("Arsenal vs Chelsea 2-1", require_allowlist=False) is True


def test_blocklist_still_applies_when_allowlist_bypassed():
    """Even with require_allowlist=False, a blocklist term still rejects the video."""
    result = is_highlight_title(
        "Arsenal vs Chelsea | Interview", require_allowlist=False
    )
    assert result is False, (
        "blocklist term 'interview' must reject even when allowlist is bypassed"
    )


# ── Invariant 4: Nott'm Forest apostrophe alias ───────────────────────────────

def test_nottingham_forest_has_apostrophe_alias():
    """Nottingham Forest FC must have a 'Nott\\'m Forest' entry in TEAM_TITLE_ALIASES.

    Regression: without this alias, broadcaster titles like
    "Nott'm Forest 2-1 Arsenal | Highlights" never match.
    """
    assert "Nottingham Forest FC" in TEAM_TITLE_ALIASES, (
        "Nottingham Forest FC must be in TEAM_TITLE_ALIASES"
    )
    aliases = TEAM_TITLE_ALIASES["Nottingham Forest FC"]
    apostrophe_aliases = [a for a in aliases if "'" in a]
    assert apostrophe_aliases, (
        f"No apostrophe-containing alias found; aliases: {aliases}"
    )


def test_nottingham_forest_apostrophe_token_matches_broadcaster_title():
    """Normalised Nott'm Forest token must appear in a normalised broadcaster title."""
    tokens = team_tokens("Nottingham Forest FC", "Nott'm Forest")
    sample_title = "Nott'm Forest vs Arsenal | Match Highlights"
    norm = _normalize(sample_title)
    assert any(tok in norm for tok in tokens), (
        f"No token matched; tokens={tokens}, norm_title={norm!r}"
    )


# ── Invariant 6: Aston Villa bare-word "Villa" token ─────────────────────────

def test_aston_villa_has_bare_villa_token():
    """'villa' bare-word token must be present for Aston Villa FC.

    Regression for commit ee41769 — the alias was absent before that fix.
    Broadcast titles often use just "Villa" without "Aston".
    """
    assert "Aston Villa FC" in TEAM_TITLE_ALIASES, (
        "Aston Villa FC must be in TEAM_TITLE_ALIASES"
    )
    tokens = team_tokens("Aston Villa FC", "Aston Villa")
    assert "villa" in tokens, (
        f"Bare 'villa' token missing; tokens: {tokens}"
    )


# ── Invariant: uniqueness-gated auto leading-word alias (Layer 1) ─────────────

def test_auto_tokens_derives_unique_leading_word():
    """A club whose leading word is unique across tracked teams gets it as a bare
    token. 'Ipswich' is unique → auto-derived, so broadcaster titles like
    'Man Utd 5-2 Ipswich' join without a manual TEAM_TITLE_ALIASES entry."""
    tokens = _auto_tokens("Ipswich Town FC", "Ipswich Town", "IPS")
    assert "ipswich" in tokens, f"unique leading word not derived; tokens: {tokens}"


def test_auto_tokens_rejects_ambiguous_leading_word():
    """A leading word shared by ≥2 tracked clubs must NOT become a bare token —
    'Manchester' (City + United) and 'Madrid' (Real + Atlético + Rayo) are unsafe."""
    man = _auto_tokens("Manchester United FC", "Manchester United", "MUN")
    assert "manchester" not in man, f"ambiguous 'manchester' leaked; tokens: {man}"
    mad = _auto_tokens("Real Madrid CF", "Real Madrid", "RMA")
    assert "madrid" not in mad, f"ambiguous 'madrid' leaked; tokens: {mad}"


def test_leading_alias_word_screens_shape():
    """_leading_alias_word skips org abbreviations and rejects generic prefixes."""
    assert _leading_alias_word("AFC Bournemouth") == "bournemouth"  # skips 'AFC'
    assert _leading_alias_word("Ipswich Town FC") == "ipswich"
    assert _leading_alias_word("Real Madrid CF") is None            # 'real' is generic


def test_leading_alias_word_skips_foreign_prefixes():
    """Non-English leading org prefixes (PAE / ŠK / FK / AS / SSC …) are skipped
    to reach the real name word for teams without a manual alias entry."""
    assert _leading_alias_word("ŠK Newtown") == "newtown"   # ŠK→sk skipped
    assert _leading_alias_word("PAE Testclub") == "testclub"
    assert _leading_alias_word("FK Someplace") == "someplace"
    assert _leading_alias_word("AS Example") == "example"
    assert _leading_alias_word("SSC Sampletown") == "sampletown"


def test_team_word_index_flags_shared_words():
    """The collision index maps a shared word to ≥2 teams and a unique one to ≤1."""
    idx = _team_word_index()
    assert len(idx.get("manchester", set())) >= 2   # City + United
    assert len(idx.get("ipswich", set())) == 1


# ── UCL small-club alias gaps (PAE AEK, ŠK Slovan Bratislava) ─────────────────

def test_pae_aek_has_aek_alias():
    """'PAE AEK' must expose 'aek' — broadcasters drop the Greek 'PAE' prefix.
    Without this only 'pae aek' is derived and titles like 'AEK 1-0 …' never match."""
    assert "PAE AEK" in TEAM_TITLE_ALIASES
    tokens = team_tokens("PAE AEK", "", "AEK")
    assert "aek" in tokens, f"bare 'aek' token missing; tokens: {tokens}"


def test_slovan_bratislava_has_slovan_aliases():
    """'ŠK Slovan Bratislava' must expose 'slovan bratislava' and 'slovan' — the
    leading 'ŠK' club prefix is otherwise not stripped, leaving only the full form."""
    assert "ŠK Slovan Bratislava" in TEAM_TITLE_ALIASES
    tokens = team_tokens("ŠK Slovan Bratislava", "", "SBA")
    assert "slovan bratislava" in tokens, f"tokens: {tokens}"
    assert "slovan" in tokens, f"bare 'slovan' token missing; tokens: {tokens}"


# ── Cape Verde: FIFA's official "Cabo Verde" ─────────────────────────────────
# Titles below are representative of FIFA's playlist naming, not copied from it.

def _names_both(title: str, home: str, away: str) -> bool:
    norm = _normalize(title)
    return (any(title_has_token(norm, t) for t in team_tokens(home, ""))
            and any(title_has_token(norm, t) for t in team_tokens(away, "")))


def test_cabo_verde_title_matches_cape_verde_fixture():
    assert _names_both("Spain v Cabo Verde | FIFA World Cup 26 Highlights", "Spain", "Cape Verde Islands")


def test_existing_cape_verde_forms_still_match():
    assert _names_both("Spain vs Cape Verde Islands | Highlights", "Spain", "Cape Verde Islands")
    assert _names_both("Spain vs Cape Verde Extended Highlights", "Spain", "Cape Verde Islands")


def test_cabo_verde_matches_in_any_case():
    assert _names_both("SPAIN V CABO VERDE | HIGHLIGHTS", "Spain", "Cape Verde Islands")
    assert _names_both("spain v cabo verde | highlights", "Spain", "Cape Verde Islands")


def test_title_naming_neither_team_does_not_match():
    assert not _names_both("Brazil v Japan | FIFA World Cup 26 Highlights", "Spain", "Cape Verde Islands")


# ── Ligue 1 channel's French titles ──────────────────────────────────────────
# Representative of the LFP channel's French match titles (forms seen on its
# journée playlists), not copied verbatim.

def test_le_mans_matches_au_mans():
    assert _names_both("Lens REMONTE 2 buts au Mans | 4ème journée - Ligue 1", "Le Mans FC", "Racing Club de Lens")
    assert _names_both("Le PSG ENCHAINE face au Mans | 6ème journée - Ligue 1", "Paris Saint-Germain FC", "Le Mans FC")
    assert _names_both("LE MANS FC - RC LENS (2-2) | Week 4 - Ligue 1", "Le Mans FC", "Racing Club de Lens")


def test_angers_matches_bare_sco_as_a_whole_word():
    assert _names_both("l'OL face au SCO, Lyon est 3e | 9ème journée - Ligue 1", "Olympique Lyonnais", "Angers SCO")
    norm = _normalize("Scotland v Spain | Highlights")
    assert not any(title_has_token(norm, t) for t in team_tokens("Angers SCO", ""))


def test_de_la_saison_blocks_only_a_season_year():
    from highlights_common import title_block_reason
    assert title_block_reason("Torres OFFRE au PSG sa 1ÈRE VICTOIRE de la saison à Brest | 4ème journée") is None
    assert title_block_reason("Le doublé de Pauleta de la saison 2003/04") is not None
    assert title_block_reason("Les 10 plus beaux buts de la saison | Ligue 1") is not None
    assert title_block_reason("Le but de la saison ? | Ligue 1") is not None


def test_czech_sestrih_reads_as_highlights():
    """AC Sparta Praha's channel labels its match highlights "SESTŘIH" (Czech);
    representative title, not copied verbatim."""
    t = "Sparta 1:1 Lillestrøm | Bod v závěru | SESTŘIH"
    assert is_highlight_title(t)
    assert _names_both(t, "AC Sparta Praha", "Lillestrøm")


def test_itv_misspelt_higlights_reads_as_highlights():
    assert is_highlight_title("HIGLIGHTS - Austria v Turkey | #EURO2024 | ITV Sport")


# ── Europa League title forms seen on TUDN / DAZN (representative titles) ─────

def test_uel_short_forms_and_misspellings_match():
    pairs = [
        ("HIGHLIGHTS - Ararat-Armenia vs AZ | UEFA Europa League - Jornada 3", "Ararat-Armenia", "AZ Alkmaar"),
        ("Viktoria Plzen vs Union | UEFA Europa League Highlights | Matchday 1", "Viktoria Plzeň", "Royale Union Saint-Gilloise"),
        ("HIGHLIGHTS - Dinamo vs N.E.C. | UEFA Europa League - Jornada 3", "GNK Dinamo Zagreb", "NEC Nijmegen"),
        ("HIGHLIGHTS - Real Sociedad vs Bounemouth | UEFA Europa League", "Real Sociedad de Fútbol", "AFC Bournemouth"),
        ("Milan vs Ferencváro | UEFA Europa League Highlights | Matchday 4", "AC Milan", "Ferencváros TC"),
        ("Beskitas vs Crystal Palace | UEFA Europa League Highlights", "Beşiktaş JK", "Crystal Palace FC"),
        ("Omonoi vs Benfica | UEFA Europa League Highlights | Matchday 3", "Omonia Nicosia", "Sport Lisboa e Benfica"),
        ("HIGHLIGHTS - Sazlburg vs Ararat | UEFA Europa League", "FC Red Bull Salzburg", "Ararat-Armenia"),
    ]
    for title, home, away in pairs:
        assert _names_both(title, home, away), title

def test_usa_short_forms_match():
    """Spanish-language "EE.UU." / "EE. UU." / "EEUU" and the English "USMNT"
    name the US team, under both names the fixture data uses."""
    titles = [
        "Resumen | EE.UU. vs Bolivia | Copa América 2024",
        "EE. UU. 2-0 Bolivia | Copa América 2024 | Resumen",
        "EEUU vs Bolivia: goles y resumen | Copa América",
        "USMNT vs Bolivia Highlights | Copa América 2024",
    ]
    for team in ("USA", "United States"):
        for title in titles:
            assert _names_both(title, team, "Bolivia"), (team, title)



def test_bare_az_matches_only_as_a_whole_word():
    norm = _normalize("Lazio vs Azerbaijan XI | Highlights")
    assert not any(title_has_token(norm, t) for t in team_tokens("AZ Alkmaar", ""))



def test_ucl_dazn_spellings_match():
    assert _names_both("Slavia Prague vs Villareal | UEFA Champions League Highlights",
                       "SK Slavia Praha", "Villarreal CF")
    assert _names_both("Bødo / Glimt vs Borussia Dortmund | UEFA Champions League Highlights",
                       "FK Bodø/Glimt", "Borussia Dortmund")
    assert _names_both("Napoli vs Bødo/Glimt | UEFA Champions League Highlights",
                       "SSC Napoli", "FK Bodø/Glimt")


def test_elversberg_matches_without_a_short_name():
    """Fixtures built from a cached record (or another provider) carry no
    football-data shortName, so "SV Elversberg" titles need the explicit entry."""
    assert _names_both("1. FC Köln vs. SV Elversberg | Matchday 11 - Bundesliga 2026/27",
                       "1. FC Köln", "SV 07 Elversberg")
    assert _names_both("SV ELVERSBERG - SC FREIBURG | Highlights | Matchday 10",
                       "SV 07 Elversberg", "SC Freiburg")


def test_league_and_tournament_title_forms_match():
    """Forms seen on broadcaster / club / league channels (representative titles)."""
    pairs = [
        ("ANOTHER Šeško Winner! | Man Utd v Palace | Highlights", "Manchester United FC", "Crystal Palace FC"),
        ("LEVANTE UD 1 - 3 R. RACING CLUB | RESUMEN LALIGA EA SPORTS", "Levante UD", "Real Racing Club de Santander"),
        ("Le résumé vidéo de FC Lorient - TéFéCé, 11ème journée", "FC Lorient", "Toulouse FC"),
        ("Paris Saint German vs Lorient | HIGHLIGHTS Ligue 1", "Paris Saint-Germain FC", "FC Lorient"),
        ("HIGHLIGHTS - Brasil vs Colombia | Copa América 2024", "Brazil", "Colombia"),
        ("HIGHLIGHTS - Estados Unidos vs Bolivia | Copa América 2024", "USA", "Bolivia"),
        ("HIGHLIGHTS - Portgual v Slovenia | #EURO2024 | ITV Sport", "Portugal", "Slovenia"),
        ("Sabitzer the hero | Netherland 2-3 Austria | Euro 2024 Highlights", "Netherlands", "Austria"),
        ("Turquía vs Paraguay | Highlights | Copa Mundial de la FIFA 2026", "Turkey", "Paraguay"),
    ]
    for title, home, away in pairs:
        assert _names_both(title, home, away), title
