"""Bilingual EN<->PT alias dictionary and search term expansion.

Editorial comic titles rarely translate literally (e.g. "Amazing Spider-Man" vs
"O Espantoso Homem-Aranha", "Punisher" vs "Justiceiro"). This module groups
equivalent titles by concept so searches in English or Portuguese find matches.

Usage:
    >>> expand_search_term("amazing spiderman").queries
    ['amazing spiderman', 'amazing Homem-Aranha', ...]

Add a character or series by adding an entry to ALIAS_GROUPS.
"""
import itertools
from dataclasses import dataclass, field

from .textutils import normalize_tokens

# Canonical concept -> accepted spellings across EN and PT.
# The first entry is typically the preferred display form.
ALIAS_GROUPS: dict[str, tuple[str, ...]] = {
    # --- Marvel: heróis principais ---
    "spider-man": ("Spider-Man", "Spider Man", "spiderman", "Homem-Aranha", "Homem Aranha"),
    "spider-woman": ("Spider-Woman", "Mulher-Aranha"),
    "spider-gwen": ("Spider-Gwen", "Gwen-Aranha", "Gwen Stacy"),
    "iron-man": ("Iron Man", "Homem-de-Ferro", "Homem de Ferro"),
    "captain-america": ("Captain America", "Capitão América", "Capitao America"),
    "captain-marvel": ("Captain Marvel", "Capitã Marvel", "Capita Marvel"),
    "black-panther": ("Black Panther", "Pantera Negra"),
    "black-widow": ("Black Widow", "Viúva Negra"),
    "hawkeye": ("Hawkeye", "Gavião Arqueiro", "Gaviao Arqueiro"),
    "scarlet-witch": ("Scarlet Witch", "Feiticeira Escarlate"),
    "doctor-strange": ("Doctor Strange", "Doutor Estranho"),
    "ant-man": ("Ant-Man", "Homem-Formiga", "Homem Formiga"),
    "wasp": ("Wasp", "Vespa"),
    "star-lord": ("Star-Lord", "Senhor das Estrelas"),
    "daredevil": ("Daredevil", "Demolidor"),
    "punisher": ("Punisher", "Justiceiro", "O Justiceiro"),
    "ghost-rider": ("Ghost Rider", "Motoqueiro Fantasma"),
    "doctor-doom": ("Doctor Doom", "Doutor Destino"),
    "green-goblin": ("Green Goblin", "Duende Verde"),
    "mysterio": ("Mysterio", "Mistério"),
    "kraven": ("Kraven", "Kraven, o Caçador", "Kraven o Cacador"),
    "sandman": ("Sandman", "Homem-Areia"),
    "lizard": ("Lizard", "Lagarto"),
    "vulture": ("Vulture", "Abutre"),
    "rhino": ("Rhino", "Rinoceronte"),
    "carnage": ("Carnage", "Carnificina"),
    "professor-x": ("Professor X", "Professor Xavier"),
    "jean-grey": ("Jean Grey", "Jean Grey", "Garota Marvel"),
    "cable": ("Cable", "Cabo"),
    # --- Marvel: equipes/franquias ---
    "avengers": ("Avengers", "Vingadores", "Os Vingadores"),
    "x-men": ("X-Men", "X Men", "Mutantes"),
    "fantastic-four": ("Fantastic Four", "Quarteto Fantástico", "Quarteto Fantastico"),
    "guardians-of-the-galaxy": ("Guardians of the Galaxy", "Guardiões da Galáxia", "Guardioes da Galaxia"),
    "shield": ("S.H.I.E.L.D.", "SHIELD", "Escudo"),
    "defenders": ("Defenders", "Defensores"),
    "thunderbolts": ("Thunderbolts", "Raio Negro"),  # versão antiga BR; mantido por compatibilidade de busca
    # --- DC: heróis principais ---
    "superman": ("Superman", "Super-Homem", "Super Homem"),
    "supergirl": ("Supergirl", "Super-Moça", "Super Moca"),
    "superboy": ("Superboy",),
    "wonder-woman": ("Wonder Woman", "Mulher-Maravilha", "Mulher Maravilha"),
    "green-lantern": ("Green Lantern", "Lanterna Verde"),
    "martian-manhunter": ("Martian Manhunter", "Caçador de Marte", "Cacador de Marte"),
    "hawkgirl": ("Hawkgirl", "Mulher-Gavião"),
    "hawkman": ("Hawkman", "Homem-Gavião"),
    "nightwing": ("Nightwing", "Asa Noturna"),
    "catwoman": ("Catwoman", "Mulher-Gato"),
    "poison-ivy": ("Poison Ivy", "Hera Venenosa"),
    "mister-freeze": ("Mr. Freeze", "Mister Freeze", "Senhor Frio"),
    "man-bat": ("Man-Bat", "Homem-Morcego"),
    "batwoman": ("Batwoman", "Mulher-Morcego"),
    "swamp-thing": ("Swamp Thing", "Monstro do Pântano", "Monstro do Pantano"),
    "constantine": ("Constantine", "John Constantine"),
    "zatanna": ("Zatanna", "Zatanna Zatara"),
    "cyborg": ("Cyborg", "Cyborgue", "Ciborgue"),
    # --- DC: equipes/franquias ---
    "justice-league": ("Justice League", "Liga da Justiça", "Liga da Justica"),
    "justice-society": ("Justice Society", "Sociedade da Justiça", "Sociedade da Justica"),
    "teen-titans": ("Teen Titans", "Jovens Titãs", "Jovens Titas", "Novos Titãs"),
    "suicide-squad": ("Suicide Squad", "Esquadrão Suicida", "Esquadrao Suicida"),
    "deadshot": ("Deadshot", "Pistoleiro"),
    "harley-quinn": ("Harley Quinn", "Arlequina", "Harley"),
    "joker": ("Joker", "Coringa"),
    "riddler": ("Riddler", "Charada", "O Charada"),
    "penguin": ("Penguin", "Pinguim"),
    "two-face": ("Two-Face", "Duas-Caras"),
    "scarecrow": ("Scarecrow", "Espantalho"),
    "bane": ("Bane",),
    "lex-luthor": ("Lex Luthor",),
    "darkseid": ("Darkseid", "Darkseid"),
    "shazam": ("Shazam", "Capitão Marvel"),  # nome BR antigo do Shazam
    "batman-family": ("Batman",),  # âncora: sem expansão (nome igual EN/PT)
    # --- Independentes / clássicos ---
    "invincible": ("Invincible", "Invencível"),
    "walking-dead": ("The Walking Dead", "Walking Dead", "Mortos-Vivos"),
    "attack-on-titan": ("Attack on Titan", "Shingeki no Kyojin", "Ataque de Titãs"),
    "teenage-mutant-ninja-turtles": (
        "Teenage Mutant Ninja Turtles", "Tartarugas Ninja", "As Tartarugas Ninja", "TMNT"),
    "star-wars": ("Star Wars", "Guerra nas Estrelas", "Guerra dos Astros"),
    "star-trek": ("Star Trek", "Jornada nas Estrelas"),
    "dragon-ball": ("Dragon Ball", "Dragon Ball Z", "Esfera do Dragão"),
    "hellboy": ("Hellboy",),
    "spawn": ("Spawn",),
    "the-boys": ("The Boys", "Os Garotos"),
    "judge-dredd": ("Judge Dredd", "Juiz Dredd"),
    "conan": ("Conan", "Conan, o Bárbaro", "Conan o Barbaro"),
    "tarzan": ("Tarzan",),
    "sherlock-holmes": ("Sherlock Holmes",),
    "doctor-who": ("Doctor Who", "Doutor Who"),
    "power-rangers": ("Power Rangers",),
    "transformers": ("Transformers",),
    "g-i-joe": ("G.I. Joe", "GI Joe"),
    "he-man": ("He-Man", "Masters of the Universe"),
    "she-ra": ("She-Ra",),
    "thundercats": ("Thundercats", "ThunderCats"),
    "x-files": ("The X-Files", "Arquivo X"),
    # --- Adjetivos editoriais frequentes (token único) ---
    "amazing": ("Amazing", "Espetacular", "Espantoso"),
    "spectacular": ("Spectacular", "Espetacular"),
    "ultimate": ("Ultimate", "Supremo", "Suprema"),
    "superior": ("Superior", "Superior"),
    "fantastic-adj": ("Fantastic", "Fantástico", "Fantastico"),
    "incredible": ("Incredible", "Incrível", "Incrivel"),
    "mighty": ("Mighty", "Poderoso", "Poderosa"),
    "uncanny": ("Uncanny", "Fabuloso", "Estranho"),
    "new": ("New", "Novos", "Nova", "Novo"),
    "dark": ("Dark", "Sombrio", "Sombria", "Trevas"),
    "dead": ("Dead", "Morto", "Mortos"),
    "black": ("Black", "Negro", "Negra", "Preto", "Preta"),
    "white": ("White", "Branco", "Branca"),
    "red": ("Red", "Vermelho", "Vermelha"),
    "green-adj": ("Green", "Verde"),
    "blue": ("Blue", "Azul"),
    "golden": ("Golden", "Dourado", "Dourada"),
    "silver": ("Silver", "Prateado", "Prateada"),
    "iron": ("Iron", "Ferro", "Ferroso"),
    "steel": ("Steel", "Aço", "Aco"),
    "stone": ("Stone", "Pedra"),
    "fire": ("Fire", "Fogo"),
    "ice": ("Ice", "Gelo"),
    "thunder": ("Thunder", "Trovão", "Trovao"),
    "lightning": ("Lightning", "Relâmpago", "Relampago"),
    "shadow": ("Shadow", "Sombra"),
    "ghost": ("Ghost", "Fantasma"),
    "phantom": ("Phantom", "Fantasma"),
    "king": ("King", "Rei"),
    "queen": ("Queen", "Rainha"),
    "prince": ("Prince", "Príncipe", "Principe"),
    "princess": ("Princess", "Princesa"),
    "war": ("War", "Guerra"),
    "love": ("Love", "Amor"),
    "death": ("Death", "Morte"),
    "life": ("Life", "Vida"),
    "night": ("Night", "Noite"),
    "day": ("Day", "Dia"),
    "sun": ("Sun", "Sol"),
    "moon": ("Moon", "Lua"),
    "star": ("Star", "Estrela"),
    "earth": ("Earth", "Terra"),
    "world": ("World", "Mundo"),
    "agent": ("Agent", "Agente"),
    "secret": ("Secret", "Secreto", "Secreta"),
    "hidden": ("Hidden", "Oculto", "Oculta", "Escondido"),
    "lost": ("Lost", "Perdido", "Perdida"),
    "last": ("Last", "Último", "Ultimo", "Última", "Ultima"),
    "first": ("First", "Primeiro", "Primeira"),
    "second": ("Second", "Segundo", "Segunda"),
    "final": ("Final",),
    "eternal": ("Eternal", "Eterno", "Eterna", "Eternos"),
    "immortal": ("Immortal", "Imortal"),
    "invincible-adj": ("Invincible", "Invencível", "Invencivel"),
    "invulnerable": ("Invulnerable", "Invulnerável", "Invulneravel"),
    "indestructible": ("Indestructible", "Indestrutível", "Indestrutivel"),
    "supreme": ("Supreme", "Supremo", "Suprema"),
    "absolute": ("Absolute", "Absoluto", "Absoluta"),
    "extreme": ("Extreme", "Extremo", "Extrema"),
    "maximum": ("Maximum", "Máximo", "Maximo"),
    "minimum": ("Minimum", "Mínimo", "Minimo"),
    "great": ("Great", "Grande", "Grandes"),
    "big": ("Big", "Grande"),
    "small": ("Small", "Pequeno", "Pequena"),
    "little": ("Little", "Pequeno", "Pequena", "Pequenino"),
    "young": ("Young", "Jovem", "Jovens"),
    "old": ("Old", "Velho", "Velha"),
    "ancient": ("Ancient", "Antigo", "Antiga", "Ancião"),
    "modern": ("Modern", "Moderno", "Moderna"),
    "future": ("Future", "Futuro"),
    "past": ("Past", "Passado"),
    "tomorrow": ("Tomorrow", "Amanhã", "Amanha"),
    "yesterday": ("Yesterday", "Ontem"),
    "today": ("Today", "Hoje"),
    "forever": ("Forever", "Eternamente", "Para Sempre"),
    "always": ("Always", "Sempre"),
    "never": ("Never", "Nunca"),
    "every": ("Every", "Todo", "Toda", "Todos", "Todas"),
}


@dataclass
class ExpansionResult:
    queries: list[str]                               # original term first
    aliases: list[str] = field(default_factory=list)  # matched concepts


def _alias_index():
    index = []
    for group, aliases in ALIAS_GROUPS.items():
        for alias in aliases:
            tokens = tuple(normalize_tokens(alias))
            if tokens:
                index.append((group, alias, tokens, "".join(tokens)))
    # Longest-match first (multi-word phrases before single words).
    index.sort(key=lambda item: (-len(item[2]), -len(item[3])))
    return index


_ALIAS_INDEX = _alias_index()


def _find_matches(term_tokens: list[str]):
    """Greedy non-overlapping [(start, end, group)] matches."""
    occupied = [False] * len(term_tokens)
    matches = []
    matched_groups: set[str] = set()
    concat_term = "".join(term_tokens)
    for group, _alias, tokens, concat in _ALIAS_INDEX:
        if group in matched_groups:
            continue
        # 1) Token sequence match
        span = None
        n = len(tokens)
        for i in range(len(term_tokens) - n + 1):
            if tuple(term_tokens[i:i + n]) == tokens and not any(occupied[i:i + n]):
                span = (i, i + n)
                break
        # 2) Concatenated match inside a single token (e.g. "spiderman" ~ "spider man")
        if span is None and len(concat) >= 4 and concat in concat_term:
            pos = 0
            for idx, tok in enumerate(term_tokens):
                tok_start = pos
                pos += len(tok)
                if tok_start <= concat_term.index(concat) < pos and not occupied[idx]:
                    span = (idx, idx + 1)
                    break
        if span:
            for j in range(span[0], span[1]):
                occupied[j] = True
            matches.append((span[0], span[1], group))
            matched_groups.add(group)
    return sorted(matches)


def expand_search_term(term: str, *, max_variants: int = 12) -> ExpansionResult:
    """Generate query variants by substituting known bilingual aliases.

    Multiple aliases in the same term produce their Cartesian product
    capped at `max_variants`.
    """
    tokens = normalize_tokens(term)
    if not tokens:
        return ExpansionResult([term], [])
    matches = _find_matches(tokens)
    if not matches:
        return ExpansionResult([term], [])

    aliases = [group for _s, _e, group in matches]
    queries: list[str] = [term]
    seen = {term.lower()}
    option_sets = [ALIAS_GROUPS[group] for _s, _e, group in matches]
    for combo in itertools.product(*option_sets):
        parts: list[str] = []
        cursor = 0
        for (start, end, _group), alias in zip(matches, combo):
            parts.extend(tokens[cursor:start])
            parts.append(alias)
            cursor = end
        parts.extend(tokens[cursor:])
        variant = " ".join(parts)
        if variant.lower() not in seen:
            seen.add(variant.lower())
            queries.append(variant)
        if len(queries) >= max_variants:
            break
    return ExpansionResult(queries[:max_variants], aliases)
