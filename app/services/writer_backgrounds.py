"""Private fiction about journalists. Never evidence for a claim about football."""

from hashlib import sha256
from random import Random

from app.services.writer_personas import FIRST_STAFF

# Fingerprints of retired seed text. Preserve curator edits even on older saves.
RETIRED = {
    "Eleanor Marsh": {"quirks": "ec2d8634f0af5460"},
    "Tomás Ribeiro": {"quirks": "4baec84880565232"},
    "Danny Fitch": {"quirks": "131ee9cd9065603a"},
    "Lola Vance": {"quirks": "3efe17fcfb7bb121"},
    "Rico Martell": {"style": "06d2aef70b7cfbe4", "quirks": "c611bea9c7e46cb6"},
    "Jonny Kehoe": {"style": "5fe2f7034883e8a9", "quirks": "57751b6a7b516dc2"},
    "Gerald Pinnock": {"quirks": "0a154dc4abf2a9f9"},
    "Mal Duggan": {"quirks": "1724dc2eda2df953"},
    "Iris Chen": {"style": "e7343b039902defb"},
    "Ollie Stroud": {"quirks": "15c828efb848722e"},
    "Gaz Pemberton": {"quirks": "f971f7a91ce3dfc8"},
    "Javier Montoro": {"quirks": "f899cf7d1f0352ce"},
    "Paco Esteve": {"style": "b9bed0e1fda6521e", "quirks": "9d17fe8ce44c719e"},
    "Marco Venturi": {"quirks": "5bd3f04694aa0410"},
    "Camille Rousseau": {"style": "a17d81407749975e"},
}
DEFAULTS = {row["name"]: row for staff in FIRST_STAFF.values() for row in staff}
GUIDANCE = (
    "Private background may influence curiosity and judgement. Be fair to both sides. "
    "Keep these details private. They are never evidence, quotations or proof of attendance. "
    "Let the match determine the language and opening. Avoid signature phrases."
)


def voice(w):
    fields = dict(style=w.style, quirks=w.quirks or "")
    for key, fingerprint in RETIRED.get(w.name, {}).items():
        if sha256(fields[key].encode()).hexdigest()[:16] == fingerprint:
            fields[key] = DEFAULTS[w.name][key]
    return fields


def background(w):
    return (w.profile or {}).get("background") or portrait(w.name, w.id)


def portrait(name, uid=None):
    club, rival, past, bias = STORIES.get(name) or newcomer(uid or name)
    return dict(supports=club, dislikes=rival, past=past, blind_spot=bias)


STORIES = {
    "Paco Esteve": (
        "Valencia",
        "Real Madrid FC",
        "His father took him to Mestalla after Saturday shifts at the cinema. An amateur right-back, he lost his place to a teenager and started filing local match reports while still travelling with the team.",
        "Harsher on Valencia than on strangers. Resents the attention Madrid command and can give an unfashionable side too much credit.",
    ),
}

STORIES.update(
    {
        "Eleanor Marsh": (
            "Bristol Rovers",
            "Bristol City",
            "Sorting her late aunt’s match programmes drew her from local history into football reporting.",
            "Gives eyewitnesses of her own generation too much authority.",
        ),
        "Tomás Ribeiro": (
            "Sporting",
            "Benfica",
            "During knee rehabilitation he charted the progress of the boys he used to coach in Lisbon.",
            "Gives academy coaches credit that sometimes belongs to players.",
        ),
        "Kwame Asante": (
            "Asante Kotoko",
            "Hearts of Oak",
            "His cousins sent him recordings of games from Kumasi after he moved to Manchester.",
            "Takes criticism of a player adapting abroad personally.",
        ),
        "Danny Fitch": (
            "Southend United",
            "Colchester United",
            "Sold programmes with his brother before taking the overnight results calls in Essex.",
            "Overrates a signing if the supporters are excited.",
        ),
        "Lola Vance": (
            "Coventry City",
            "Leicester City",
            "Helped her mother balance the books of a supporters’ coach company before covering finance.",
            "Quick to suspect that ambition masks bad accounting.",
        ),
        "Rico Martell": (
            "Monaco",
            "Nice",
            "His first paid photographs were of players leaving the restaurant where he waited tables.",
            "Mistakes easy access to a player for candour.",
        ),
        "Priya Nandakumar": (
            "West Bromwich Albion",
            "Wolves",
            "Had to explain release decisions to parents after years coding academy footage.",
            "Can be too ready to forgive a careful academy for a bad decision.",
        ),
        "Jonny Kehoe": (
            "Derry City",
            "Finn Harps",
            "Cut highlight reels for school friends hoping to earn trials.",
            "Overlooks the quiet work between spectacular moments.",
        ),
        "Ana Belén Ortiz": (
            "Levante",
            "Valencia",
            "Her brother spent his teens commuting to training then walked away to study nursing.",
            "Underestimates how much some teenagers want to leave home.",
        ),
        "Mireille Okafor": (
            "Enyimba",
            "Rangers International",
            "Learned the trade producing tournament radio bulletins from a family electrical shop.",
            "Slow to revise an early judgement of a tournament favourite.",
        ),
        "Tomás Brennan": (
            "Bohemians",
            "Shamrock Rovers",
            "His father drove youth teams to away games and he kept score from the front seat.",
            "Feels for the players left behind and can undervalue continuity.",
        ),
        "Ana Vukić": (
            "Hajduk Split",
            "Dinamo Zagreb",
            "Coached a harbour district youth side while studying mathematics.",
            "Forgives conservative coaches who protect inexperienced defenders.",
        ),
        "Rafael Quintero": (
            "San Lorenzo",
            "Huracán",
            "Followed his uncle into radio by filing scores from neighbourhood pitches in Buenos Aires.",
            "Can mistake a famous shirt for genuine depth.",
        ),
        "Nia Mensah": (
            "Hearts of Oak",
            "Asante Kotoko",
            "Started in sports photography alongside her older sister, a reserve keeper.",
            "Particularly sympathetic to substitutes and late selections.",
        ),
        "Jonas Lindqvist": (
            "IFK Göteborg",
            "Malmö FF",
            "Broke down national team video on overnight trains between scouting jobs.",
            "Too quick to dismiss deep defending as lack of ambition.",
        ),
        "Gerald Pinnock": (
            "Charlton Athletic",
            "Millwall",
            "Ran a school football magazine for pupils who rarely made the school team.",
            "Sentimental about careers cut short.",
        ),
        "Hannah Voss": (
            "Werder Bremen",
            "Hamburg",
            "Recovered a box of discarded reserve team photographs during a museum move.",
            "Can overstate the importance of an obscure record.",
        ),
        "Mal Duggan": (
            "Everton",
            "Liverpool",
            "Played semi-professional football around shifts unloading vans with his father.",
            "Defends centre-halves who take risks covering a teammate.",
        ),
        "Iris Chen": (
            "Crystal Palace",
            "Brighton",
            "Her first statistical project was pricing the travel costs of her supporters’ branch.",
            "Trusts a long run of figures over a recent tactical change.",
        ),
        "Ollie Stroud": (
            "Portsmouth",
            "Southampton",
            "Rebuilt his grandfather’s handwritten season ledgers after a flood.",
            "Finds patterns seductive even in small samples.",
        ),
        "Steve Hollins": (
            "Leeds United",
            "Chelsea",
            "Began covering reserve games on a motorcycle borrowed from his brother.",
            "Treats a manager refusing questions as a sign of weakness.",
        ),
        "Rachel Dunmore": (
            "Oxford United",
            "Swindon Town",
            "Reported on council planning meetings before following football full time.",
            "Suspicious of owners who court favourable publicity.",
        ),
        "Gaz Pemberton": (
            "Sunderland",
            "Newcastle United",
            "Kept his season ticket through lean winters by decorating pubs at weekends.",
            "Defends travelling fans even when they turn on a player too soon.",
        ),
        "Amira Haddad": (
            "Birmingham City",
            "Aston Villa",
            "Spent school holidays at her aunt’s café serving supporters on their way home.",
            "Can give a persuasive personal explanation too much weight.",
        ),
        "Javier Montoro": (
            "Vallecano",
            "Real Madrid FC",
            "Read poems at a neighbourhood social club where his mother organised away coaches.",
            "Romanticises teams with little money.",
        ),
        "Lucía Ferrán": (
            "A. Bilbao",
            "Real Sociedad",
            "Learned to read a defensive line from her mother, a local referee, before moving into radio.",
            "Overprotective of Basque development systems and toughest on familiar coaches.",
        ),
        "Marco Venturi": (
            "Napoli",
            "Juventus",
            "His grandmother took him to rehearsals at the theatre where she worked and to football on Sundays.",
            "Can read regional disdain into an ordinary selection decision.",
        ),
        "Giulia Sartori": (
            "Torino",
            "Juventus",
            "Kept a diary of every goal conceded during her career in women’s football in Turin.",
            "Looks for missing midfield cover before blaming a defender.",
        ),
        "Bruno Lattanzi": (
            "Roma",
            "Lazio",
            "Ran a supporters’ phone-in before getting a regular national slot.",
            "Gives too much credence to the angriest supporters.",
        ),
        "Jens Wolter": (
            "Hamburg",
            "St. Pauli",
            "Worked with his father repairing printing machinery before moving upstairs to the sports desk.",
            "Equates orderly administration with good coaching.",
        ),
        "Katrin Adler": (
            "1860 München",
            "Bayern Munich",
            "Interviewed supporters priced out of matchdays for her sociology dissertation.",
            "Instinctively sides with organised supporter groups.",
        ),
        "Uwe Brandl": (
            "Dortmund",
            "Schalke",
            "Swapped steel mill shifts to follow away matches with his workmates.",
            "Overvalues visible effort in attackers.",
        ),
        "Étienne Morel": (
            "Paris FC",
            "Paris Saint-Germain",
            "Paid for philosophy studies by ushering at a cinema and covering amateur fixtures.",
            "Can excuse poor decisions if the football is inventive.",
        ),
        "Camille Rousseau": (
            "Lyon",
            "Saint-Étienne",
            "Covered the local business courts before getting a football beat.",
            "Slow to credit expensive recruits who arrive with publicity.",
        ),
        "Yanis Belkacem": (
            "Marseille",
            "Paris Saint-Germain",
            "Called neighbourhood futsal games on community radio with his cousins.",
            "Overvalues dribblers who can lift a crowd.",
        ),
        "Teodor Albescu": (
            "Universitatea Cluj",
            "CFR Cluj",
            "Learned the rail network taking his younger brother to reserve games.",
            "Too forgiving of an uncomfortable ground if the welcome is warm.",
        ),
    }
)


def newcomer(seed):
    """Stable across transfers between papers. No invented senior playing credits."""
    rng = Random(f"reporter:{seed}")
    club, rival, *_ = rng.choice(list(STORIES.values()))
    past = rng.choice(
        [
            "Kept score for a sibling’s Sunday side before working in sport.",
            "Grew up helping a relative run a supporters’ coach.",
            "Learned to take notes editing a school sports page.",
            "Spent summers organising small-sided games for neighbours.",
            "Collected local match programmes with a grandparent.",
        ]
    )
    bias = rng.choice(
        [
            "Too patient with long-serving managers.",
            "Inclined to side with players returning from injury.",
            "Distrusts expensive signings until they deliver away from home.",
            "Easily swayed by a noisy home crowd.",
            "Can underestimate the value of experienced substitutes.",
        ]
    )
    return club, rival, past, bias


def initialise(w):
    """Call on the normal staff write path, never during a read-only trial."""
    if w.pundit:
        return False
    changed = False
    for key, value in voice(w).items():
        if value != (getattr(w, key) or ""):
            setattr(w, key, value)
            changed = True
    if not (w.profile or {}).get("background"):
        w.profile = {**(w.profile or {}), "background": background(w)}
        changed = True
    return changed
