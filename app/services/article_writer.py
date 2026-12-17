"""Write one article from one story lead, in one outlet's voice (docs/media-plan.md, step 3).

Only the commission and assigned voice go to the writer. Retain the full notebook locally
for checks and pictures. The writer's own dated archive answers travel with the draft.
"""

from __future__ import annotations

import json
import random
import re
import time
from collections import Counter
from datetime import date

from flask import current_app
from sqlalchemy.engine import Connection

from app.extensions import db
from app.models import world as world_models
from app.models.outlet import Outlet
from app.services.archive_research import Research
from app.services import ai_settings, luna, vera, vera_memory, dated_stats, editorial_evidence, match_replays, story_notebooks, world_queries as q
from app.services.ai_settings import get_checker_model, get_papers_model, get_top_model, resolve_ai_api_key, text_checks_on
from app.services import desk_tools, writer_answers, fact_check, features, fourth_wall, memories, pundits, story_leads_title
from app.services.story_leads import Lead
from app.services.story_writer import ARTICLE_RULES, StoryError, copied_text, level_score_faults, request_json, request_with_questions, winner_faults

# How long an article is, by its place in the edition.
PROMINENCE = {
    "lead": "the front-page lead: 450-700 words",
    "standard": "a standard article: 250-400 words",
    "brief": "a brief for the paper's In Brief column, read as one entry of the day's log: 60-120 words, one or two "
             "paragraphs, the news itself in the first sentence (who, what, the score or the fee), then the one detail that "
             "matters; no scene-setting opening",
    "feature": "a long feature: 700-1000 words, with two to four short section headings, each on its own line",
    "column": "a long column: 1100-1500 words, with three to five short section headings, each on its own line",
    "matchday": "a long match-day article: 800-1200 words, with a short section heading on its own line for each big game or group of games",
}

# A column's opening, whatever the edition's deal of forms.
COLUMN_OPENINGS = {"travel_log": "Open in a way of your own that suits this piece and is unlike every opening in the_last_columns (in the notebook's story facts)."}

# Each article of an edition opens and is headlined in its own way, so an edition does not read as one formula.
OPENINGS = (
    "Open on one vivid moment of the story, told as a scene.",
    "Open with the single number that matters most.",
    "Open with a short quote from someone in the story.",
    "Open with what was at stake before it happened.",
    "Open wide, on the bigger picture, then narrow to the story.",
    "Open with a sharp contrast: then and now, them and us, expected and real.",
    "Open with a question that the article answers.",
    "Open with the verdict, stated boldly, then earn it.",
)
HEADLINES = (
    "a pun or a play on words",
    "plain and punchy, led by a strong verb",
    "a question",
    "a short quote from the story",
    "very short: three to six words",
    "built on a number",
    "a bold verdict",
)
TEMPERATURE = 0.8  # more freedom than the archive's own texts
# Extra direction for some kinds of story.
KIND_NOTES = {
    "supporter_view": (
        "Write a sharp signed football opinion piece about the particular argument this game leaves supporters with. "
        "These supporters are simulated individual viewpoints. Paraphrase them in the journalist's voice, never invent "
        "interviews, direct quotes, attendance, polls or a consensus. Leave out personality labels and the machinery of "
        "memory. Use a single telling recollection only when it sheds light on the present dispute. Treat inherited "
        "history as club lore. A personal pick is a preference, never evidence of availability or the manager's motives. "
        "An earlier preference can change. Don't manufacture disagreement. Give the strongest footballing defence "
        "of a decision you criticise. A loan scorer played for the borrowing club. Avoid a match recap, stock outrage, "
        "roll calls and tidy morals. Vary whose argument gets the last word."),

    "legend_profile": "This is a retrospective of a great career, not news. When still_playing is false, he stopped playing "
                      "long ago (stopped_playing_after, years_since_his_last_season): write it as history, looking back, and "
                      "never as a retirement, a farewell or a last game happening now.",
    "inquest": "This is the inquest, the post-mortem the English papers run when a side that should have done well did not: "
               "sharp, skewering, unsparing, in the paper's voice. It asks who is to blame and answers: the manager's choices, "
               "the big names who did not deliver (the_big_names_and_how_they_played, the_poorest_regulars), the costly "
               "signings, the worst defeats, the exit. The manager is in the dock as English papers put him there: his "
               "substitutions and what followed them, the men he left on the bench or dropped, his shape, the in-form players "
               "he never called up (the_managers_choices_in_the_exit_game, in_form_players_he_did_not_call_up); say plainly "
               "which choices the critics will not forgive. Opinions, verdicts, scorn and invented colour are free (a fan's "
               "fury, a pundit's sneer, the mood on the flight home), as long as nothing contradicts the facts; quotes "
               "only in character. The squad's promise is told as a pundit would, from what_their_squad_promised, never "
               "with a rating, a rank or a number. Not a match report: the case against them, built point by point.",
    "pundit_column": "An opinion column by the columnist named in the facts, in the first person and in his voice (his persona and "
                     "style). He played the game: he judges the story in the facts as a former player, with opinions, not a "
                     "match report. Hard facts only from the notebook. He may tell at most ONE memory, only from "
                     "a_memory_he_may_tell, briefly, as a man remembering; never retell anything in "
                     "already_told_in_his_earlier_columns, and never take the angle of his_last_columns again. He mentions "
                     "people he knows only as people_he_knows_in_this_story gives them (played together at X; his manager at Y) "
                     "and his feelings only as how_he_feels_about_them gives them; invent no shared moments, no phone calls, "
                     "no private words.",
    "pundit_joins": "News: the paper announces a new columnist, a retired player. Tell his career from the facts and what he will "
                    "write about; quotes from him are fine if they fit his character.",
    "pundit_leaves": "News: the paper's columnist leaves for a job in the game (the facts name it). Brief and warm.",
    "career_end": "This is news: his playing career has just ended, after the season named in the facts. He played in that last "
                  "season unless the facts say he played no games: never invent that he did not figure or sat it out. The save does not "
                  "record his last game or a send-off: do not invent one, and do not make a story of its absence either.",
    "where_now": "This is a 'where are they now' feature: a great player of the past and the job he does today. Look back "
                 "on the playing days and bring the reader to the present.",
    "appointment": "This is news: a former player has just been appointed to a staff job.",
    "scouting": "This is a scouting report: your scouts have watched him closely. Describe what they saw and his standout "
                "traits in a scout's language, with concrete moments rather than labels: the moments come only from the games in "
                "his_games (of his_games_season), with his minutes, goals and assists as given there; a game not listed, or one he sat "
                "out, holds no moment of his, and a team's result is never his performance. With no games listed, write of "
                "his qualities, not of games. Nobody knows how good a player will "
                "become: you may guess, as scouts and journalists do, but never state his future as a fact, and never give "
                "ratings or numbers for his ability. scout_view is one scout's private note: build on it in your own words, "
                "never quote it, and do not compare him with 'his age group'.",
    "performance": "This is about one player's display in one match: put him at the centre and tell the match through what he "
                   "did, using the game's match report (match_report) for the moments and the numbers that matter.",
    "sending_off": "This is about a red card in a big match: the moment, what it cost his side and how the match turned "
                   "after it. Use the game's match report (match_report) for the minute and what followed.",
    "smash_and_grab": "This is a win against the run of play: the beaten side had the ball, the shots and the better chances "
                      "(expected goals), the winners took theirs. Tell how, with a few of the match report's numbers; do not "
                      "explain what expected goals are.",
    "league_round": "This is the match-day article: one piece on a league's round of games, in place of many small reports. "
                    "Tell the big_games one by one, the most important first, each with its goals, its player of the match and "
                    "what it did to the places, as a reporter who saw the whole round; the stories_of_the_day (a big performance, "
                    "a sending-off, a win against the run of play) belong to their games. Then the other results in a sentence or "
                    "two, naming only the notable, and what the round did to the table: the leaders, who climbed and who fell. "
                    "Report the present, not history.",
    "misfiring": "This is about a player who is not finishing his chances: his league goals are far below the expected goals "
                 "of the chances he has had. Tell it with the numbers given (goals, expected goals, shots, how long since his "
                 "last goal), what it costs his club, and that the chances keep coming, which is the hopeful part. When "
                 "of_them_penalties is given, the penalties are in both his goals and his expected goals. Do not explain what "
                 "expected goals are.",
    "clinical": "This is about a player finishing far above his chances: his league goals are far above the expected goals of "
                "the chances he has had. Tell it with the numbers given, as a hot streak and a question: skill, or luck that "
                "will run out. When of_them_penalties is given, the penalties count in both. Do not explain what expected goals are.",
    "tired_legs": "This is about a player worn down by the games. In the game's terms this is fatigue, the tiredness that builds "
                  "over weeks of matches and that only a real rest clears, not the short tiredness after one game that a day or "
                  "two cures. Tell it from his_state, the games he has played this month, his ratings of late against the "
                  "season's, and the games to come, and put the manager's choice: rest him or risk him. Do not invent an injury "
                  "or a medical opinion.",
    "run": "This is about a club's run of form now: the run, how it was built (the recent results) and where it leaves them "
           "in the table. When pressure_on_the_manager is in the facts, the manager's position is part of the story; say he "
           "is under pressure, never that he is sacked or will be.",
    "derby": "This is a derby report: the result, the goals and what it means between two clubs that count each other "
             "rivals. The earlier meetings give the recent history of the fixture; do not invent older history.",
    "transfer_interest": "Clubs are after a player: who, and what it means for his club. No wage or fee is known at this stage "
                         "(a contract is negotiated only after a bid is accepted): name none. The interest "
                         "is from the game's own lists; a rumoured club has not acted. The clubs after him are the story and the headline; "
                         "a club that has him among dozens on its list ('also on the lists of', with the list's size) is a footnote "
                         "at most, never the headline, never 'circling'. Say the window status if known; never invent an offer, an agent's words or the player's wish.",
    "transfer_bid": "A bid has been made, agreed, completed or has collapsed, with its fee and dates. Tell it as a market story: "
                    "the money, the club's need, the player's position; an agreed deal names when he joins; a collapsed one says "
                    "it fell through without inventing why.",
    "promised_report": "This is the report of a game this paper previewed: the promise kept. Tell the result, the goals and "
                       "what it means, and settle what the preview said (what_we_said: the expected shapes, the key duels, who "
                       "was missing, what each side needed) against what happened, in a sentence or two, without quoting it at "
                       "length; refer to it as our preview, never mock it. Choose the length: a full report when the facts carry "
                       "a story (goals, cards, an upset, a run), about 250 words when the game was ordinary.",
    "preview": "This is a preview of a game still to be played, both sides' next game in its competition: why it matters (the "
               "table, the form, a derby), who is missing and how the last meetings went. The piece is about this game; later "
               "games may be named only as what lies ahead. Never give the result or write as if it has been played; you may say what "
               "each side needs. The expected line-ups are each side's usual system and usual players without the injured: "
               "a 'system on the tactics screen' fact is that side's actual set-up (shape, style, mentality, each role) and "
               "may be used as fact. "
               "say 'expected' or 'likely', never that the team has been announced. The key duels set a winger against the "
               "full-back facing him, with their average ratings in recent games. A record with a formation (home_record_with_their_...) is "
               "that side's results over the last year when it played its expected formation; a record against a formation "
               "(home_record_against_a_...) its results against teams playing the formation the other side is expected to use. "
               "attribute_duels are the game's own attributes (1-20) of players who are expected to meet: a winger against "
               "the full-back facing him, a striker against the centre-backs in the air or in behind. Use one or two as the "
               "battles to watch; the numbers are true, the outcome is not known. A system against stronger (or weaker) sides is "
               "the shape that side has used against such opponents over the last year, when it differs from its usual one: "
               "the expected line-up is in that shape. It is a habit, not an announcement. danger_men, in_form and out_of_form "
               "come from each side's last five matches with a report (ratings oldest first): name the threat and the form. "
               "last_meeting_with_team_sheets is the last time they met: the shapes, the elevens, the goals, and who from "
               "that day's eleven is not in the expected eleven now (and why, when known) and who is new. home_fitness and "
               "away_fitness are the game's own condition, match sharpness and fatigue of expected starters who are not fully "
               "fit, short of sharpness or tired, on the date given: a doubt or a tired legs story, not an injury. home_expected_goals_and_points and away_... "
               "compare each side's league points with the points its chances deserved (from xG): a side far above may be "
               "riding its luck or finishing well, one far below wasting chances.",
    "injury_blow": "This is news: a player has just been injured and will be out for weeks. Say what he has, how long he is "
                   "expected to be out and what his club loses (his position, the games he misses). The return date is the "
                   "medical staff's estimate, not a certainty.",
    "underperformer": "This is about a big name below his level this season: his league numbers and his average rating "
                      "after a few games. Report it as the season so far, fair to him; do not predict he will stay poor.",
    "overperformer": "This is about a little-known player doing far better than his name: his league numbers and his "
                     "average rating this season. Report it as the season so far; do not predict he will stay this good.",
    "expectations": "This is about a club far from where its standing in the league suggests: the table place against "
                    "the place its standing suggests, the points and the form. Report the season so far; it is early "
                    "when few games are played.",
    "check_in": "This is a check-in on a club in an unusual place: a big club that went down, or a small club that came up. "
                "Tell how their season is going from the notebook: the place, the points, the form, last season, the manager, "
                "the scorers and the regulars. It is a mid-season look, not a verdict; promotion, play-off or relegation places "
                "only as the notebook's league_rules give them.",
    "stat_watch": "This is about a scoring pace: the league's top scorer, his goals and games this season and who chases "
                  "him. Report it as the season so far.",
    "system_change": "This is about a team that has changed its system: the usual shape, the new one, the results in each and "
                     "a new manager if there is one. Only the shapes are known (who played where), not the instructions: do not "
                     "invent pressing, roles or tactics beyond them.",
    "position_change": "This is about a player moved to a new role: where he used to play, where he plays now and how he does "
                       "there (starts, average rating, goals and assists in each). Do not invent why he was moved.",
    "dropped": "This is about a regular who has lost his place: he was on the bench, no injury is recorded, and someone else "
               "plays in his slot (a new signing, a youngster). Report it as a fact of the team sheets; do not invent a "
               "quarrel, a reason or what the manager said.",
    "breakthrough": "This is about a youngster who has broken into the team: his age, his slot, his starts and ratings, and "
                    "whose place he has taken.",
    "partnership": "This is about a pair who play together and the team's record with them and without one of them; the "
                   "verdict (strong or struggling) comes from those numbers. Report it as the season so far.",
    "tactical_trend": "This is about a league's systems this season: how often each shape is used and the points a game it "
                      "wins, and which clubs use which. Only the shapes are known, not instructions.",
    "unsettled": "This is about an unsettled player: the concern the game records (he wants to move on, a new deal, to go "
                 "home, more games, or was left out of a squad), since when, and whether he has told his team-mates. Say only "
                 "the stage the facts give: a concern he keeps to himself is not public; told to his team-mates is dressing-room "
                 "talk; team-mates who think he is treated unfairly have taken his side. Do not invent an agent, a transfer "
                 "request, a quarrel with the manager or what anyone said in public.",
    "tournament_shock": "This is about a surprise at a major tournament: a side among the favourites knocked out by a much "
                        "weaker one, or an outsider into the last four. How strong each side is is a judgement of the squads "
                        "on paper, not from the federation or the bookmakers: say 'on paper' or 'the stronger squad', never "
                        "a rating or a rank, and never that the federation demanded or expected anything.",
    "fans_objective": "This is about a defeat by the rival the club's supporters most want beaten: the save lists it among their "
                      "objectives for the club, with how much it matters to them. Do not invent what the supporters or the "
                      "manager said, a protest, a banner or a chant.",
    "objectives_verdict": "This is the verdict on a club's season against what its board and supporters asked of it (the save's "
                          "Club Vision): the objectives met and failed, each with the fact that settles it. Do not invent the "
                          "board's reaction, a meeting, a vote of confidence or a sacking.",
    "transfer_request": "This is about a transfer request: the player has asked his club to let him leave, because he wants a "
                        "new challenge. Give the date, his season, his other grievances and the club's position as the facts "
                        "give them. The club's answer is not known: do not say it accepted, refused or listed him, and do not "
                        "invent a fee, a suitor or an agent.",
    "dressing_room": "This is about a dressing room taking sides: the team-mates who think a player has been treated unfairly, "
                     "whether they come from his own circle or other circles, and his own grievance. It is dressing-room talk, "
                     "not a public row: do not invent statements, a revolt, a transfer request or the manager's answer.",
    "settled": "This is about a player's concern that has ended: what it was and how long it lasted. The save does not say "
               "what ended it: do not invent a talk with the manager, a new contract or a promise.",
    "tie_report": "This is the report of one knockout game of a big continental cup: the round and the leg, the score and "
                  "the goals in order, then the tie: the first leg, the aggregate, who goes through and how, and what they "
                  "reach. Say only what the tie facts give: no draw for the next round, no opponent they do not name.",
    "knockout_round": "This is the knockout round piece: one long article on a big continental cup's knockout games since the "
                      "last editions, every game in it. Open with the biggest story (a giant out, a comeback, a rout), then "
                      "give each game its own paragraph, in the games' order: the score, the goals in order and how they went "
                      "in, and the tie (the first leg, the aggregate, who goes through and how). Say only what each game's "
                      "facts give: no draw for the next round, no opponent they do not name.",
    "knockout_preview": "This is the preview of a big continental cup's coming knockout games, all in one piece: open with the "
                        "tie that matters most, then give each tie its own paragraph: the round and the leg, the tie as it "
                        "stands, the form, who is missing, the last meetings. Never give a result or write as if a game has "
                        "been played. ",
    "tie_preview": "This is the preview of one knockout game of a big continental cup: the round and the leg, the tie as it "
                   "stands (the first leg, the aggregate), what the winner reaches, the form, who is missing, the last "
                   "meetings. Never give the result or write as if it has been played. The piece is about this game. ",
    "continental_round": "This is the round-up of a continental competition's games since the last editions (the region fact "
                         "says which part of the world: never call a South American cup European): the results, the "
                         "biggest clubs' first, and the groups or the league phase as they stand; in the knockout rounds, "
                         "each tie as the results give it. Lead with the biggest story "
                         "of the round (a giant beaten, a club through or out, a rout), then the rest; say what the table means "
                         "for the next matchday. Report only the results and tables given. Tell each game's goals only as "
                         "the_goals_in_order gives them: in that order, and who led only as the score after each goal says. "
                         "Use eyewitness_details for the delivery on the matching goal. "
                         "In a group or a league phase one game puts no club out or through: never say so.",
    "european_nights": "This is about one country's clubs in continental competition since the last editions (the region fact "
                       "says where: Europe, or South America for the Libertadores; never call it Europe otherwise): every "
                       "result in every continental competition and where they stand in their groups. Write it for that country's readers: how their "
                       "clubs fared, who flew the flag and who let it down, and what comes next. Report only the results given.",
    "travel_log": "This is the Away Days column: a first-person piece about one trip to one game, in the year the notebook gives, never shorter than 1,100 "
                  "words. The piece is yours to make. Nobody has planned it: you decide what it is about, where it opens, how it runs, whether it has section "
                  "headings, and what, if anything, happens on the day. Follow whatever is most alive about this place, this club and this game, and write the "
                  "piece that only this trip could give. There are no parts to fill and no order to keep. The trip may be the road, the town, a person, a meal, a "
                  "club's past, the weather, an argument, or something nobody asked for. Most days nothing goes wrong: he gets there, he gets in, he watches the game. "
                  "Do not invent a mishap to give the piece a plot, and do not repeat one the_last_columns already had. this_trip gives the_game_is, the kind of day "
                  "out; running_thread, when given, is an old habit of his that you may touch on or leave out. "
                  "The trip itself is invented and you are free in it, and here this note overrules the article rules: the meals and stalls, trains and buses, rooms, "
                  "weather, the people he meets, their names and what they say are yours to make up, with confidence and in particulars. Keep real places true where "
                  "you know them. Never tell the reader what you do not know or will not invent, never say that a detail is missing, and never speak of a notebook, an "
                  "archive, supplied or given figures, or coordinates: he was there, and he writes as a man who was there. If the facts seem to disagree about where a "
                  "ground is, pick one and go on. "
                  "Only the football is fixed: the score, the scorers and minutes, how_the_goals_went_in (only give a build-up with explicit evidence for this goal), the crowd, and "
                  "the club's record in the_home_club, the_visitors and meetings_before (the honours in the_home_club are the whole record, the oldest under today's "
                  "competition names, so a 1912 title is the league of that level then). The game is at most a quarter of the piece. Somewhere in it the reader learns "
                  "who the home club is, its real history before our day as a well-read traveller knows it and the notebook's decades since, told as a story and not "
                  "as a list; how much and where is your choice. "
                  "the_last_columns are the column's last pieces, with how_it_ran as the first sentence of each paragraph: this piece must be unlike them in its way "
                  "in, its course, its kind of day, its headline's wording and its stock figures. "
                  "Particular things only: no 'passionate fans', no 'hidden gem', no 'football is life "
                  "here', no list of generic charms. Mention an earlier stop when it fits. "
                  "journey_from_the_last_stop gives the distance and the days: the road he took must fit them (a long journey is a flight). "
                  "the_clubs_past says how much of the club's history this piece may tell: never a season-by-season recital of rises "
                  "and falls, and no list of record holders. his_memories_of_the_road are his own earlier trips: he may recall one, "
                  "briefly and only where it truly fits, as a man remembers; never retell a whole trip. "
                  "On the pitch you may invent moments (a chance, a save, a shot against the post, the tension of a shoot-out) as "
                  "long as nothing contradicts the_game: the score at every minute follows its goals and their minutes, and no goal, "
                  "scorer, minute, result or player's age differs from it. It is the notebook's year, decades on from "
                  "our day: no event, person or price of the 2020s; history older than that is fair. The match facts and the club's "
                  "archive years are the notebook's and nothing more.",
    "interview": "This is a question-and-answer interview with the person named, on the hook given. Six to ten questions in the "
                 "interviewer's voice, his answers in character and in the first person: his memories of the clubs, seasons, "
                 "honours and awards the notebook lists, what he does now, what he thinks of the game. His opinions are free; his "
                 "facts are the notebook's and nothing more: no game, goal, team-mate, manager, fee or date the notebook lacks. "
                 "His character and the people in his life (people_in_his_life: whom he is close to, whom he dislikes, who "
                 "backs him) are the interview's spine: ask about them by name, let him answer as the man he is, and let a "
                 "grudge or a debt show. Set the scene in two sentences first.",
    "under_pressure": "The press reports that a club's board are losing patience with the manager and that a coming game "
                      "could decide his fate. It is a report, not a sacking: say so. The results given show why.",
    "national_squad": "This is about a national team's new squad: who is in, who is left out, and the manager's thinking. It is the "
                      "squad for a tournament only when the_finals_squad_for says so; when games_played_since_the_last_squad is given, it "
                      "is the squad for those games, so tell it as past. Lead with "
                      "the biggest name left out or brought in. The squad, the caps, the starts, the injuries and the club form are "
                      "facts: tell them as given. A left-out player's why is given only when it says so; when no_reason_known is there, "
                      "say the manager has given none. You may speculate on the shape and the strategy from the_shape (the squad's lines "
                      "before and now, the usual shape, the manager's preferred one), but say it is the paper's guess. 'Uncapped' is a "
                      "fact; never call anyone's call-up his first unless told so. No squad was announced at a press conference: no quotes "
                      "from the manager on it.",
    "club_accounts": "This is about a great club's money, told when its accounts come out. the_story says which way it goes. No paper sees a private club's "
                     "books: every figure is rounded and comes from the accounts or people close to the club, so write about, reported or believed, and "
                     "never make a figure more exact. Say what the sums mean: wages, debt and an overdraft like this cannot go on, or a pile of cash like this "
                     "is what rivals dream of. What may come next is the paper's guess, and say so: a forced sale, a takeover, administration and points "
                     "docked. None of it has happened unless told; invent no owner, sale, bid, loan or statement. Quotes only from unnamed people close to the club, "
                     "and never with a figure in them.",
    "title_clinched": "A league title has been won with games still to play: no other club can reach the champions' points. Say that plainly and early, and say on which day it was settled (title_won_on): the champions have not been presented with the trophy yet and the season is not over. ",
    "points_docked": "This is about a club with points taken off in the league. points_taken_off is a fact. The reason is not known unless given; when "
                     "their_money shows the club deep in the red, the paper may suggest that money is the reason and say it is suggesting. Its money figures are "
                     "rounded and reported: say about or believed. Invent no ruling, date, hearing or statement.",
    "squad_dropped": "This is about one well-known international left out of his country's squad; it is a tournament squad only when "
                     "the_finals_squad_for says so. His caps and his starts show what "
                     "he has been to the team; his why is given only when it says so, and no_reason_known means nobody has said. "
                     "likely_replacements are the new names in his part of the team: the paper's guess at who takes his place, so say "
                     "so. Imagine how he takes it from his character and how he gets on with the manager (when given): colour, in "
                     "his own manner, never a fact or a number of your own. the_shape allows a guess at a change of plan, as a guess.",
    "goal_award": "This is about a goal award (Goal of the Month and the like): the winning goal first, then the others in "
                  "order, each in its game. Tell how each went in only as the_goals_in_order says (the kind of shot, the range, "
                  "the height); no distances in metres. Only describe a build-up or corner side if recorded for this game.",
    "crisis": "This is about a well-known club or nation in crisis: a squad this good (the_squad: its best players) taking "
              "far fewer points than it should. The results given are the crisis; tell them as they are, with the players who "
              "should be winning these games, the manager and the board when given, and the mood. the_story says whether it "
              "begins or goes on. Never print the papers' own reading as a number of its own: no ratings, no expected points.",
    "crisis_over": "This is about a well-known club or nation whose crisis is over: the games that ended it, and how the "
                   "results have caught up with a squad this good. Tell the bad run before only as the results given.",
    "vacancy": "A club without a manager, and the men the press link with the job (some have denied it or said nothing). "
               "No appointment is known: never name one.",
    "transfer_rumour": "A press report that a club is after a player, with the fee reported. No bid is known: say it is a "
                       "report. The fee is as reported, rounded.",
    "loan_offer": "A club asked to borrow a player on loan. Say who asked, when, and the outcome only as given; no fee "
                  "exists for a loan, and none of the player's value is a fee.",
    "war_of_words": "Two managers have traded words at press conferences; the exchanges are the game's own headlines for "
                    "their answers, with the date, the match and the tone. Tell the feud: who started it, how it escalated, what "
                    "the result between them was, what is next. Paraphrase the spirit of each answer in your own words; quote no "
                    "line that is not a headline given, and invent no further exchange.",
    "kings_wage": "A player the followed club sold is paid a king's wage abroad: his wage now (as given, rounded as the game "
                  "shows it), the deal that took him, his years at the club, and what the club's best-paid player earns for "
                  "contrast. Lively, but report only the figures given; do not invent bonuses, taxes or quotes.",
    "contract_running_down": "A regular's deal at the followed club runs out within a year: his wage, the end date, his age, his "
                             "season and his mood (from the game). Say what the club risks and what it might do, without inventing "
                             "talks, offers or the player's words.",
    "giant_killing": "A smaller side beat a bigger one. When the story's facts give the_tie, the game is one leg of a two-legged "
                     "tie: give the first leg, the aggregate and who goes through exactly as the_tie says, and count a lead or a "
                     "margin only from those scores. A side that goes through has not lost the tie, and a tie that is over has "
                     "no fight left in it. the_final says whether the game was the final: when it says no, the winner has won "
                     "no cup and the competition goes on (give the round only as the facts give it).",
    "manager_out": "A high-profile club's manager has gone: how (sacked, resigned, retired, as given), his spell's record and "
                   "honours, where the club stands, and the successor when one is named. Do not invent the board's words, a "
                   "pay-off or candidates.",
    "scouting_follow_up": "This paper scouted this player a year ago (or two years ago: years_since_our_report), and looks him up "
                          "again: what we said then (what_we_said) and what has happened since (his moves, his seasons, his injuries, "
                          "the level a scout sees now). Settle our call honestly: right, early, or wrong, and say why, from the "
                          "facts given only. Refer to it as our report. Do not invent quotes, fees or games. Add to your JSON "
                          "answer a field \"verdict\" with one word, \"right\", \"early\" or \"wrong\": the paper's call on its own report.",
    "club_report": "This is the report of one game of the club this paper follows, told as of that game's day: its other "
                   "games, before or after, have pieces of their own, so never lead with one or put it in the headline. The "
                   "result, the goals, the "
                   "player of the match, what it means in the table. When what_we_said is there, settle what our preview said "
                   "against what happened in a sentence or two, as our preview, never mocked. Choose the length: a full "
                   "report when the facts carry a story, about 250 words when the game was ordinary, and a brief (60-120 words) "
                   "when the treatment says so (a friendly). Report only what is given.",
    "club_preview": "This is the preview of the next game in its competition of the club this paper follows, for its readers: "
                    "why it matters, the table, the form (the league_season facts are the whole record: no other defeat or draw), "
                    "who is missing, the last meetings, and what the drama facts say. The piece is about this game; later games "
                    "may be named only as what lies ahead. Never give the "
                    "result or write as if it has been played. A brief (60-120 words) when the treatment says so (a friendly).",
    "tournament_report": "This is the report of one game of a major international tournament (the World Cup, a continental "
                         "championship): the round, the score, the goals, the player of the match, what it means in the group or "
                         "the bracket, and our clubs' players who were in it. When the notebook has the full match report, use it; "
                         "when it has only 'players we know of', those are the only players you may describe. Report only what is given.",
    "tournament_preview": "This is a preview of a game to come in a major international tournament: the round, what both sides "
                          "have done in the tournament so far, the group as it stands, our clubs' players in the two squads, and "
                          "the last meetings. Do not invent line-ups, injuries or quotes.",
    "tournament_round_up": "This is the round-up of a major international tournament since the last editions: where it stands, "
                           "the results of the cycle, the groups, the top scorers, the games to come and how our clubs' players "
                           "have done. Lead with the biggest story. Report only the results and tables given.",
    "our_players_at_tournament": "This is about the followed clubs' players at a major international tournament: what each did "
                                 "in the games of the cycle (minutes, goals, assists, rating) and so far, and their nations' next "
                                 "games. Write it for the club's readers. Report only what is given.",
    "tournament_group": "This is the preview of one group of a major international tournament before it starts: the sides by "
                        "the strength of the squads they called up (and their reputation, which can differ: a big name with a thin squad "
                        "or a strong squad without the name is a story) and their best-known players, the games and their dates, our clubs' players "
                        "in the squads, and, when the facts say so, why it is the group of death or that the holders are in it. "
                        "Say who should go through and who could slip, from the squad strength given; describe a squad in words, never as a number. Do not invent results, line-ups, "
                        "injuries or quotes: no game has been played.",
    "tournament_field": "This is the big preview of a major international tournament before it starts: the favourites by "
                        "the strength of their squads (described in words, never as numbers), the holders, the groups and the group of death, the best-known players to watch, and our clubs' "
                        "players in the squads. Set the scene like the first page of a tournament special. No game has been "
                        "played: do not invent results, line-ups, injuries or quotes.",
    "tournament_team_guide": "This is the paper's guide to one side before a major international tournament starts: where its "
                             "squad ranks in the field (in words, never as a number), the manager, the best-known players and one "
                             "young one to watch, the form coming in, its record at this tournament when given, its group and games, "
                             "and our clubs' players in the squad. Close with what would count as a good tournament for them. No "
                             "game of the tournament has been played: invent no result, line-up or injury.",
    "tournament_bracket": "This is the road to the final of a major international tournament: the knockout rounds so far, the "
                          "ties to come, who is still in it and the path each side took. Lead with the biggest story of the "
                          "knockout rounds (a giant out, a shoot-out, a favourite's easy road). Report only the ties given, and do "
                          "not say who meets whom after the ties to come unless the facts say so.",
    "player_of_the_tournament": "This is the piece after the final of a major international tournament: who won it and how, the "
                                "best-rated players over the tournament, the top scorers, and how our clubs' players did. Name a "
                                "player of the tournament from the ratings and goals given, and say why. Report only what is given.",
    "international_round": "This is the round-up of a national teams' competition since the last editions (World Cup or "
                           "European Championship qualifiers, a Nations League, a tournament): the results, the biggest nations "
                           "first, the groups as they stand and the scorers. Lead with the biggest story (a giant held, a nation "
                           "through, a rout) and say what the groups mean. Report only the results and tables given.",
    "national_team": "This is about one country's national team since the last editions: its results, its scorers, where it "
                     "stands in its group and its next games. Write it for that country's readers. Report only what is given; "
                     "do not invent the manager's words or a squad announcement.",
    "expected_points": "This is about a team whose points are far from what its chances deserve: expected points come from the "
                       "quality of the chances each side had in each game (xG). Above expected can be clinical finishing, a "
                       "goalkeeper in form or luck; below can be wasted chances or a leaky defence. The finishing and defending "
                       "facts say which. Report it as the season so far; do not invent individual chances.",
    "transfer": "This is transfer news. When the facts have same_position_players_who_left, same_position_injured_now or "
                "competing_for_the_place, say where he fits: whom he replaces, who is out, and whom he competes with.",
}

# The writer's picture (27 Oct 2026): the one who wrote the piece knows its place and moment best; the fixed scenes per kind
# gave every story of a kind the same stadium. Picture models draw names as strangers, text and numbers as nonsense.
PICTURE_RULE = ("The picture is one or two sentences for a photographer: the single moment from your piece that a press photograph "
                "of it would show, only what a camera sees: the place, the people by their role and look (a goalkeeper in amber, "
                "an old man in a flat cap), the weather and light, the colours. No names of people, clubs or grounds, no "
                "numbers, scores, words, signs, crests or logos, and no feelings or story.")
PICTURE_MAX = 500

PROMPT = (
    "Journalist\nYou are {writer}, writing for {name}{tagline}. {persona}The outlet's voice: {voice} Write {length} about the story in "
    "the supplied notebook, published on {published}, in your own way. The notebook's dates are when things happened, and "
    "the paper comes out on {published}: tell each game and event on its own day ('on Monday', 'on 29 December', 'three days "
    "ago'), and use 'today', 'tonight' or 'this afternoon' only for what happened on {published} itself. {opening} The headline: {headline_form}. Do not open "
    "the standfirst or the article with a player's age ('At just 19…'), and do not use the 'Name: description' headline "
    "pattern. Build the article around the story's angle (the notebook's story.headline says what the "
    "news is); use the background on people, clubs and the competition only where it serves the story. Never refer to 'the "
    "record', 'recorded here' or where the facts come from. A club's title_runs say which runs of titles go on and which "
    "ended, and how: for any run, use them, never the background. When the notebook has few facts, write shorter than the range; "
    "never pad with repetition or minor results. " + ARTICLE_RULES + " Write in British "
    "English, in your voice and the outlet's. Return a JSON object {{\"headline\": \"...\", \"standfirst\": \"...\", \"body\": "
    "\"...\", \"picture\": \"...\"}}: a headline in the outlet's style of at most 14 words, a standfirst of one sentence, the body "
    "as plain paragraphs separated by blank lines, with no Markdown, bullets, byline or labels, and the picture. " + PICTURE_RULE
)


def lead_to_dict(lead: Lead) -> dict:
    return {"kind": lead.kind, "headline": lead.headline, "date": lead.date.isoformat(), "score": lead.score,
            "facts": lead.facts, "refs": lead.refs, "beats": sorted(lead.beats), "slug": lead.slug}


def lead_from_dict(data: dict) -> Lead:
    return Lead(data["kind"], data["headline"], date.fromisoformat(data["date"]), float(data["score"]), data.get("facts") or {},
                list(data.get("refs") or []), set(data.get("beats") or []), data.get("slug"))


def article_notebook(connection: Connection, lead: Lead, published: date) -> dict:
    """The lead's facts and the background of the people and clubs it names."""
    issue_day = published
    published = _as_of(lead, issue_day)
    notebook: dict = {"published_on": issue_day.isoformat(), "facts_as_of": published.isoformat(),
                      "story": {"kind": lead.kind.replace("_", " "), "headline": lead.headline, "date": lead.date.isoformat(),
                                "facts": editorial_evidence.match_facts(connection,lead,published)}}
    people, clubs = [], []
    results = (lead.facts or {}).get("results", []) if lead.kind == "continental_round" else []
    notes = match_replays.eyewitness_details(connection, lead.refs, results) if "preview" not in lead.kind else []
    if notes:
        notebook["eyewitness_details"] = notes
    for ref in lead.refs:
        kind, _, rest = ref.partition(":")
        if kind == "edition" and "competition_season" not in notebook:
            competition_uid, _, year = rest.partition(":")
            edition = _edition(connection, int(competition_uid), int(year))
            if edition:
                notebook["competition_season"] = edition
        elif kind == "match" and "match_report" not in notebook and "preview" not in lead.kind and rest.split(":")[0] <= str(published):
            day, home, away = rest.split(":")
            fixture = q._one(connection, "select id, home_goals, away_goals from fixtures where date = :d and home_uid = :h "
                                         "and away_uid = :a", d=day, h=int(home), a=int(away))
            report = story_notebooks.match_report_facts(connection, fixture["id"]) if fixture else None
            replayed = match_replays.notebook_facts(connection, fixture["id"]) if fixture else None
            if report or replayed:
                # 5 Dec 2026: a round's notebook carried one game's report with no word of which game, and a writer put
                # Darmstadt's ground under Stuttgart v Dortmund
                names = q.teams(connection, [int(home), int(away)])
                score = f" {fixture['home_goals']}-{fixture['away_goals']} " if fixture["home_goals"] is not None else " v "
                game = (f"{names.get(int(home), {}).get('name', home)}{score}{names.get(int(away), {}).get('name', away)}, "
                        f"{date.fromisoformat(day):%-d %B %Y}")
                notebook["match_report"] = {"fixture_id": fixture["id"], "the_game": game + " (this report is of this one game only)", **(report or {})}
                if replayed:
                    notebook["match_report"]["replay"] = replayed
            elif fixture and "players_we_know_of" not in notebook:  # the report is gone: the rows kept for the followed players
                known = story_notebooks.known_players_facts(connection, fixture["id"])
                if known:
                    notebook["players_we_know_of"] = known
        elif kind == "person":
            person = _person(connection, int(rest), published)
            if person:
                people.append(person)
        elif kind == "club":
            club = _club(connection, int(rest), published)
            if club:
                clubs.append(club)
    if people:
        notebook["people"] = people
    if clubs:
        notebook["clubs"] = clubs
    sides = _sides(connection, lead)
    if 1 <= len(sides) <= 2:
        until = _as_of(lead, published)
        if games := editorial_evidence.recent_results(connection, sides, until):
            notebook["recent_results"] = games
    if len(sides) >= 2:
        # a transfer's own player is the story, not a connection: listed with his years at the selling club, he read
        # as a returning old boy ("Gérson comes home" to a club he had never played for)
        mover = {int(ref.split(":")[1]) for ref in lead.refs if ref.startswith("person:")} if lead.kind == "transfer" else set()
        links = _connections(connection, sides[0], sides[1], mover) + _connections(connection, sides[1], sides[0], mover)
        if links:
            notebook["connections"] = links
    if settled := story_leads_title.writer_facts(connection, lead.refs, published):
        notebook["league_titles_already_won"] = settled
    if record := editorial_evidence.form_record(notebook):
        notebook["archive_count_of_the_last_games"] = record
        games = notebook["story"]["facts"]["the_last_games"]
        split = editorial_evidence.competition_split(connection, lead.refs, games, published)
        notebook["form_scope"] = "Competitive games across competitions. Points are a form measure."
        if split:
            notebook["form_dates_by_competition"] = split
    return _for_writer(notebook)


# Facts the finder needs for ranking but a writer turns into odd prose ("after 159 editions").
_NOT_FOR_WRITERS = ("editions_played_before",)


CONNECTIONS = 8  # players with a past at the other club, at most
CLUB_BACKGROUND_LIMIT = 1200  # characters of a club's background text in an article's notebook


def _sides(connection: Connection, lead: Lead) -> list[int]:
    """The two clubs (or national teams) of a story: a final's or a title's first two, a match's sides, or its club refs."""
    sides: list[int] = []
    for ref in lead.refs:
        kind, _, rest = ref.partition(":")
        parts = rest.split(":")
        if kind == "edition":
            sides += [r["team_uid"] for r in q._rows(connection, "select team_uid from edition_places where competition_uid = :c "
                                                                 "and year = :y and place <= 2 order by place",
                                                     c=int(parts[0]), y=int(parts[1]))]
        elif kind == "match":
            sides += [int(parts[1]), int(parts[2])]
        elif kind == "club":
            sides.append(int(parts[0]))
    return list(dict.fromkeys(uid for uid in sides if uid))


def _connections(connection: Connection, club: int, other: int, leave_out: set[int] = frozenset()) -> list[dict]:
    """Players now at one club who once played for the other: when, how much, and what they won at that other club.
    Every field names the club it is about: a field called "there" was read as the player's new club."""
    names = q.teams(connection, [club, other])
    rows = q._rows(connection, "select p.fm_uid, p.name, min(ps.season_start) first, max(ps.season_start) last, "
                               "sum(ps.starts + ps.substitute_appearances) games, sum(ps.goals) goals from people p "
                               "join teams now on now.fm_uid = p.team_uid join player_seasons ps on ps.person_uid = p.fm_uid "
                               "join teams was on was.fm_uid = ps.team_uid where coalesce(now.club_uid, now.fm_uid) = :club "
                               "and coalesce(was.club_uid, was.fm_uid) = :other and ps.kind in (1, 2, 3) group by p.fm_uid "
                               "having games > 0 order by games desc limit :n", club=club, other=other, n=CONNECTIONS)
    found = []
    for r in rows:
        if r["fm_uid"] in leave_out:
            continue
        won = [h for h in q.player_honours(connection, r["fm_uid"]) if h["place"] == 1 and h["team_uid"] == other]
        found.append({"player": r["name"], "now_at": names.get(club, {}).get("name"),
                      "formerly_at": names.get(other, {}).get("name"),
                      "seasons_at_former_club": f"{q.season_label(r['first'])} to {q.season_label(r['last'])}",
                      "games_at_former_club": r["games"], "goals_at_former_club": r["goals"],
                      "trophies_won_at_former_club": len(won)})
    return found


def _for_writer(value):
    """Facts as a writer should see them: fees as a newspaper writes them (fee_pounds 41728360 becomes
    fee "£41.7m"); a competition's "edition" called its season; no euro copies, no reputation numbers,
    no "run" of one."""
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            if (key.endswith(("_euros", "_reputation")) or key in _NOT_FOR_WRITERS
                    or (key == "titles_in_a_row" and (item or 0) < 2)):
                continue
            if key.endswith("_pounds") and isinstance(item, (int, float)):
                out[key.removesuffix("_pounds")] = f"£{item / 1e6:.1f}m" if item >= 1e6 else f"£{round(item / 1e3)}k"
            else:
                out[key.replace("edition", "season")] = _for_writer(item)
        return out
    if isinstance(value, list):
        return [_for_writer(item) for item in value]
    return value


EDITION_KEYS = ("status", "winner", "runner_up", "previous_winner", "top_scorers")


def _edition(connection: Connection, competition_uid: int, year: int) -> dict | None:
    """The competition edition behind a title: the final and its scorers, the leaders, the top scorers."""
    edition = story_notebooks.edition_notebook(connection, competition_uid, year)
    if edition is None:
        return None
    row = {key: edition[key] for key in EDITION_KEYS if edition.get(key)}
    if edition.get("final"):
        row["final"] = _winner_side(edition["final"], edition.get("winner"))
        if row["final"].get("penalties"):
            kicks = _shoot_out(connection, competition_uid, row["final"]["date"])
            if kicks:
                row["final"]["shoot_out_in_order"] = kicks
        final = q._one(connection, "select id from fixtures where competition_uid = :c and date = :d and home_goals is not null",
                       c=competition_uid, d=row["final"]["date"])
        report = story_notebooks.match_report_facts(connection, final["id"]) if final else None
        if report:
            row["final"]["match_report"] = report
    if edition.get("table"):
        row["table_top"] = edition["table"][:4]
    if row.get("top_scorers"):
        row["top_scorers"] = [{k: v for k, v in s.items() if k != "penalties"} for s in row["top_scorers"][:3]]
    return row


def _shoot_out(connection: Connection, competition_uid: int, day: str) -> list[dict]:
    """The kicks of a final's penalty shoot-out, in order: team, taker, scored or missed."""
    final = q._one(connection, "select * from fixtures where competition_uid = :c and date = :d and home_penalties is not null",
                   c=competition_uid, d=day)
    if final is None:
        return []
    names = q.teams(connection, [final["home_uid"], final["away_uid"]])
    return [{"team": names.get(final["home_uid"] if g["side"] == 0 else final["away_uid"], {}).get("name"),
             "taker": g["name"], "scored": g["kind"] == 4}
            for g in q._rows(connection, "select g.side, g.kind, p.name from goals g left join people p on p.fm_uid = g.scorer_uid "
                                         "where g.fixture_id = :f and g.kind in (4, 5) order by g.seq", f=final["id"])]


def _winner_side(final: dict, winner: str | None) -> dict:
    """The final told from the winner's side: "Ponferrada beat Real Sociedad 1-0", so the order cannot go wrong."""
    if not final.get("score") or winner not in (final.get("home"), final.get("away")):
        return final
    home_goals, away_goals = final["score"].split("-")
    won_at_home = final["home"] == winner
    row = {"date": final["date"], "winner": winner, "beaten": final["away"] if won_at_home else final["home"],
           "score": f"{home_goals}-{away_goals}" if won_at_home else f"{away_goals}-{home_goals}"}
    if final.get("after_extra_time"):
        row["after_extra_time"] = True
    if final.get("penalties"):
        home_pens, away_pens = final["penalties"].split("-")
        row["penalties"] = f"{home_pens}-{away_pens}" if won_at_home else f"{away_pens}-{home_pens}"
    if final.get("scorers"):
        row["scorers"] = final["scorers"]
    return row


YOUTH_INTAKE = 14  # world_queries.TRANSFER_KINDS


def _person(connection: Connection, uid: int, published: date) -> dict | None:
    p = q._one(connection, "select p.*, n.adjective from people p left join nations n on n.fm_uid = p.nation_uid where p.fm_uid = :u", u=uid)
    if p is None:
        return None
    row: dict = {"name": p["name"]}
    age = q.age_on(p["birth_date"], published) if p["birth_date"] else None
    if age and age >= 15:
        row["age"] = age
    if p["adjective"]:
        row["nationality"] = p["adjective"]
    if p["team_uid"]:
        row["club_now"] = q.teams(connection, [p["team_uid"]]).get(p["team_uid"], {}).get("name")
    latest = q.latest_attributes(connection, uid) or {}
    character = q.character_words(latest.get("traits"))
    if character:  # the game's hidden traits in words: what the club and the scouts know of the man
        row["character"] = ", ".join(character)
    if latest.get("preferred_moves"):  # the game's player traits: his habits on the ball, never how one goal went in
        row["how_he_plays"] = ", ".join(latest["preferred_moves"]).lower()
    from app.services import moods

    people = moods.people_in_his_life(connection, uid)
    if people:  # whom he likes and dislikes, who likes and dislikes him, with the game's reasons
        row["people_in_his_life"] = people
    mind = moods.frame_of_mind(connection, uid)
    if mind:
        row["frame_of_mind"] = mind
    try:
        press = moods.press_words(connection, uid, published)
    except Exception:  # noqa: BLE001 - an archive imported before the press answers were read has no table yet
        press = None
    if press:  # the game's headlines for his press answers and for what others said of him: the spirit, never the words
        row["in_the_press"] = press
    news = moods.news_words(connection, uid, published)
    if news:  # the game's news about him: links with jobs, a board losing patience, pundits naming him, rumoured bids
        row["in_the_news"] = news
    expected = season_expected(connection, uid, published)
    if expected:
        row["this_season_expected"] = expected
    rows = dated_stats.player_rows(connection,uid,published)
    spells = sorted((r for r in dated_stats.spells(rows,combine=True) if r["games"]),key=lambda r:r["last"],reverse=True)
    if spells:
        row["career"] = {"from":q.season_label(rows[0]["season_start"]),"to":q.season_label(rows[-1]["season_start"]),
                         "club_games":sum(r["games"] for r in spells),"club_goals":sum(r["goals"] for r in spells),
                         "clubs":len({r["team_uid"] for r in rows if r["kind"]==1})}
        if (q.game_date(connection) or published)<=published:
            row["career"].update(_caps_words(connection,uid))
        names = q.teams(connection, [s["club"] for s in spells])
        row["career_by_club"] = [f"{names.get(s['club'], {}).get('name', 'unknown club')} {q.season_label(s['first'])}"
                                 + (f" to {q.season_label(s['last'])}" if s["last"] != s["first"] else "")
                                 + f": {s['games']} games, {s['goals']} goals" for s in spells]
    if p["team_uid"]:
        joined = q._one(connection, "select t.date, t.kind, t.fee, f.name from_name from transfers t join teams n on n.fm_uid = t.to_uid "
                                    "left join teams f on f.fm_uid = t.from_uid join teams now on now.fm_uid = :team "
                                    "where t.person_uid = :u and coalesce(n.club_uid, n.fm_uid) = coalesce(now.club_uid, now.fm_uid) "
                                    "and t.date<=:day order by t.date desc limit 1", u=uid, team=p["team_uid"],day=str(published))
        if joined and joined["kind"] == YOUTH_INTAKE:
            row["joined_club_now"] = f"came through the club's youth intake on {joined['date']}"
        elif joined:
            row["joined_club_now"] = (f"{q.TRANSFER_KINDS.get(joined['kind'], 'joined').lower()} from {joined['from_name'] or 'no club'} on "
                                      f"{joined['date']}" + (f", £{joined['fee'] / 1e6:.1f}m" if joined["fee"] else ""))
    if p["reputation_world"] is not None:
        row["world_standing"] = _standing(p["reputation_world"])
    if p["staff_job"] == "Manager":
        profile = q.manager_profile(connection, uid)
        if profile:  # the game's own profile: what kind of coach he is
            row["manager_profile"] = {k: v for k, v in {"coaching_style": profile["coaching_style"], "tactical_style": profile["tactical_style"],
                                                        "preferred_formation": profile["preferred_formation"]}.items() if v}
    talk = moods.public_talk(connection, uid, published)
    if talk:  # only what has reached his team-mates; a concern he keeps to himself is not told
        row["dressing_room_talk"] = talk
    if p["staff_job"]:
        team = q.teams(connection, [p["staff_team_uid"]]).get(p["staff_team_uid"], {}).get("name")
        row["works_now_as"] = f"{p['staff_job']} at {team}" + (f", since {p['staff_since']}" if p["staff_since"] else "")
    return row


def _club(connection: Connection, uid: int, published: date) -> dict | None:
    c = q._one(connection, "select c.name, n.name country, t.reputation from clubs c left join nations n on n.fm_uid = c.league_nation_uid "
                           "left join teams t on t.fm_uid = c.fm_uid where c.fm_uid = :u", u=uid)
    if c is None:
        return None
    row: dict = {"name": c["name"]}
    if c["country"]:
        row["country"] = c["country"]
    season = published.year if published.month >= 7 else published.year - 1
    league = q._one(connection, "select c.name, c.level, count(*) n from player_seasons ps join competitions c on c.fm_uid = ps.league_uid "
                                "where ps.team_uid = :u and ps.kind = 1 and ps.season_start in (:s, :p) group by ps.league_uid "
                                "order by ps.season_start desc, n desc limit 1", u=uid, s=season, p=season - 1)
    if league:
        row["league"] = league["name"]
        if league["level"]:
            row["league_level"] = league["level"]
    titles = q._one(connection, "select count(*) n from edition_places p join competitions c on c.fm_uid = p.competition_uid "
                                "where p.team_uid = :u and p.place = 1 and c.scope in ('league', 'cup', 'continental') "
                                "and exists(select 1 from competition_editions e where e.competition_uid=p.competition_uid "
                                "and e.year=p.year and e.decided_on<=:d)", u=uid, d=str(published))
    if titles and titles["n"]:
        row["major_titles"] = titles["n"]
    if c["reputation"] is not None:
        row["stature"] = _standing(c["reputation"])
    runs = _title_runs(connection, uid, published)
    if runs:
        row["title_runs"] = runs
    background = story_notebooks.club_background(uid, limit=CLUB_BACKGROUND_LIMIT)
    if background:
        row["background"] = background
    return row


TITLE_RUN = 3  # wins in a row that make a run worth naming
_PLACE_WORDS = {2: "the runners-up", 3: "third", 4: "fourth"}


def _title_runs(connection: Connection, uid: int, published: date) -> list[str]:
    """Each trophy the club has won in runs: how often it won it, the last time, and every run of TITLE_RUN or more, said
    whole: still going or ended, and how. The background text names runs loosely, and a writer once ended the wrong one
    ("the run of 41 league titles ended in 2062/63", the season it won the 41st). Only the longest run was given before,
    so a writer read 'Carabao Cup: 10 in a row, ended after 2050/51' as 'not lifted since', though Chelsea won six in a
    row from 2052/53 and again in 2060/61 (26 Oct 2026)."""
    found = []
    for honour in q.club_honours(connection, uid):
        labels = {int(x[:4]): x for x in honour["seasons"] if x[:4].isdigit()}
        past = q._rows(connection, "select season_label from competition_editions where competition_uid=:c and decided_on<=:d",
                       c=honour["competition_uid"], d=str(published))
        allowed = {r["season_label"] for r in past}
        years = sorted(y for y in labels if labels[y] in allowed)
        if not years:
            continue
        runs, start = [], years[0]
        for previous, year in zip(years, years[1:]):
            if year != previous + 1:
                runs.append((start, previous))
                start = year
        runs.append((start, years[-1]))
        long = [(a, b) for a, b in runs if b - a + 1 >= TITLE_RUN]
        if not long:
            continue
        latest = q._one(connection, "select e.year, e.season_label from competition_editions e where e.competition_uid = :c "
                                    "and e.decided_on <= :d order by e.decided_on desc limit 1", c=honour["competition_uid"], d=str(published))
        name = q._one(connection, "select name from competitions where fm_uid = :c", c=honour["competition_uid"])
        if latest is None or name is None:
            continue
        parts = []
        for a, b in long:
            span = f"{b - a + 1} in a row, {labels[a]} to {labels[b]}"
            if labels[b] == latest["season_label"]:
                parts.append(f"{span}, still going (won the latest, {latest['season_label']})")
            elif int(latest["season_label"][:4]) == b + 1:
                place = q._one(connection, "select place from edition_places where competition_uid = :c and year = :y and team_uid = :u",
                               c=honour["competition_uid"], y=latest["year"], u=uid)
                how = f"finished {_PLACE_WORDS.get(place['place'], 'lower')}" if place else "did not win it"
                parts.append(f"{span}, ended in {latest['season_label']} (the club {how})")
            else:
                parts.append(f"{span}, ended after {labels[b]}")
        found.append(f"{name['name']}: won {len(years)} times, the last in {labels[years[-1]]}; runs: " + "; ".join(parts))
    return found


_STANDING = (  # the game's reputation bands, each in several wordings so no phrase becomes the papers' habit
    (9000, ("a global giant", "among the very biggest clubs in the game", "a household name on every continent",
            "a superclub", "one of the sport's great powers")),
    (7500, ("internationally famous", "a big name abroad", "known far beyond its borders", "a club with a worldwide following",
            "a regular name in the international game")),
    (6000, ("well known across its continent", "a respected name in continental football", "a familiar name beyond its league")),
    (4000, ("well known at home", "a national name", "a club its country knows well")),
    (2000, ("known locally", "a modest club with a local following", "a small club")),
)


def _standing(reputation: int) -> str:
    """The game's reputation (0-10 000) in words, so the writer does not quote the number; a different wording each time."""
    for floor, words in _STANDING:
        if reputation >= floor:
            return random.choice(words)
    return random.choice(("little known", "an obscure club", "hardly known outside its town"))


# Phrases the papers lean on too much: a fixed list, and the phrases most used in recent articles.
CLICHES = ("far ahead of his age", "ahead of his age group", "for his age group", "against his age group", "famous across the world",
           "one of the biggest names in world football", "the question now is", "goal difference of plus")
OVERUSED_ARTICLES = 200  # the recent articles searched for overused phrases
OVERUSED_IN = 5  # a four-word phrase in this many of them is overused
OVERUSED_SHOWN = 20
_STOP = {"the", "of", "a", "and", "in", "to", "his", "at", "for", "with", "on", "that", "was", "is", "as", "he", "it", "by",
         "from", "an", "has", "have", "be", "their", "they", "who", "had", "but", "this", "not", "were", "which"}
_overused_cache: dict = {}


def overused_phrases() -> list[str]:
    """The fixed clichés and the four-word phrases (without names) found in many recent articles."""
    cached = _overused_cache.get("phrases")
    if cached and time.monotonic() - cached[0] < 300:
        return cached[1]
    from app.models.world_soccer_article import WorldSoccerArticle

    bodies = [body for (body,) in db.session.query(WorldSoccerArticle.body).order_by(WorldSoccerArticle.id.desc())
              .limit(OVERUSED_ARTICLES)]
    counts: Counter = Counter()
    for body in bodies:
        words = re.findall(r"[A-Za-z][A-Za-z'’-]*", body or "")
        grams = set()
        for i in range(len(words) - 3):
            gram = words[i:i + 4]
            if (any(word[0].isupper() for word in gram) or sum(word.lower() in _STOP for word in gram) > 2
                    or any(word in ("th", "st", "nd", "rd") for word in gram)):  # "77th" leaves a bare "th"
                continue  # names and competitions may repeat; mostly small words are not a phrase
            grams.add(" ".join(word.lower() for word in gram))
        counts.update(grams)
    found = [gram for gram, n in counts.most_common(OVERUSED_SHOWN * 3) if n >= OVERUSED_IN]
    phrases = list(dict.fromkeys(list(CLICHES) + found))[:len(CLICHES) + OVERUSED_SHOWN]
    _overused_cache["phrases"] = (time.monotonic(), phrases)
    return phrases


def pick_writer(outlet: Outlet, rng: random.Random | None = None) -> dict:
    """One of the outlet's writers, at random; the outlet's byline when it has no staff."""
    staff = [writer.as_dict() for writer in outlet.staff]
    return (rng or random).choice(staff) if staff else {"id": None, "name": outlet.byline, "persona": "", "style": "", "quirks": ""}


SEASON_EXPECTED_GAMES = 3  # games with the figures before a season line is worth giving


def season_expected(connection: Connection, uid: int, published: date) -> dict | None:
    """His expected figures this season (from 1 July) in the games whose reports gave them (xA and a keeper's on-target xG
    faced are read since 14 Dec 2026): xG, xA, and for a keeper the expected goals prevented. ``games`` says how many
    games they cover, so a writer never takes them for the whole season when reports are missing."""
    start = date(published.year if published.month >= 7 else published.year - 1, 7, 1)
    row = q._one(connection, "select count(*) games, sum(mp.xg) xg, sum(mp.goals) goals, sum(mp.xa) xa, sum(mp.assists) assists, "
                             "sum(mp.key_passes) key_passes, count(mp.xg_on_target_faced) kept, "
                             "sum(case when mp.xg_on_target_faced is not null then mp.xg_on_target_faced - coalesce(mp.goals_conceded, 0) end) xgp, "
                             "sum(case when mp.xg_on_target_faced is not null then mp.goals_conceded end) conceded "
                             "from match_players mp join fixtures f on f.id = mp.fixture_id where mp.person_uid = :u and mp.played > 0 "
                             "and (mp.xa is not null or mp.xg_on_target_faced is not null) and f.date >= :s and f.date <= :p", u=uid, s=start.isoformat(), p=published.isoformat())
    if not row or (row["games"] or 0) < SEASON_EXPECTED_GAMES:
        return None
    out = {"games_with_these_figures": row["games"]}
    if row["kept"] and row["kept"] >= SEASON_EXPECTED_GAMES:
        out.update(expected_goals_prevented=f"{row['xgp']:+.2f}", goals_conceded=row["conceded"],
                   note="expected goals prevented: the expected goals of the shots on target he faced less the goals he let in; "
                        "above 0, better than an average keeper")
        return out
    if (row["xg"] or 0) < 0.5 and (row["xa"] or 0) < 0.5:
        return None
    out.update(expected_goals=round(row["xg"] or 0, 2), goals=row["goals"], expected_assists=round(row["xa"] or 0, 2),
               assists=row["assists"], key_passes=row["key_passes"])
    return out


def _persona(writer: dict) -> str:
    parts = [f"Who you are: {writer['persona']}" if writer.get("persona") else "",
             f"How you write: {writer['style']}" if writer.get("style") else "",
             f"Your habits: {writer['quirks']}" if writer.get("quirks") else ""]
    from app.services.writer_backgrounds import GUIDANCE

    background = writer.get("background")
    if background:
        parts.append(f"{GUIDANCE} {background}")
    return " ".join(part.rstrip(".") + "." for part in parts if part) + (" " if any(parts) else "")


def pick_form(rng: random.Random | None = None) -> dict:
    """An opening and a headline form, chosen at random (an edition deals them out with deal_forms)."""
    rng = rng or random.Random()
    return {"opening": rng.choice(OPENINGS), "headline": rng.choice(HEADLINES)}


def deal_forms(count: int, rng: random.Random | None = None) -> list[dict]:
    """Different openings and headline forms for the articles of one edition."""
    rng = rng or random.Random()
    openings, headlines = list(OPENINGS), list(HEADLINES)
    rng.shuffle(openings)
    rng.shuffle(headlines)
    return [{"opening": openings[i % len(openings)], "headline": headlines[i % len(headlines)]} for i in range(count)]


def desk_notes(notebook):
    return json.dumps(notebook, ensure_ascii=False, default=str, separators=(",", ":"))


# Only structured, dated lead evidence. Never promote a pitch, writer memory or generated prose to a fact.
DESK_FIELDS = """
competition date home away score round stage the_tie who_goes_through the_shoot_out_score
player person manager club team age nationality position season match_day country priority_competition
status kind from to his_club bidder bid_date status_known_since completes_on clubs_after_him rumoured
the_club_after_him reported_fee fee rising_with_add_ons_to the_bid on reported_on in_charge_since
winner runner_up decided_on milestone club_goals goals_this_season previous_record_holder previous_record
players role together without_one_of_them age_now team_now years_since_our_report seasons_since
champions points_now title_won_on games_left_when_it_was_won second points_clear_of_second
place points played form run recent_results team_sheets_read systems games_this_cycle
new_job at since club_games main_club_as_a_player now the_manager_who_left linked_with_the_job
award for given the_goals_in_order next_game left_out his_time_at_the_club trip_number this_stop the_game
what_he_does_now hook player_of_the_match goals record leader table_changes big_games other_results results
home_place away_place home_place_now away_place_now home_in_their_own_league away_in_their_own_league
last_meetings table_top table_bottom groups_now career his_season honours home_injured away_injured
home_returns away_returns home_danger_men away_danger_men the_last_games points_from_them
""".split()
DESK_LIMIT = 1800


def commission_facts(lead, notebook):
    """Prefer the notebook's cutoff-corrected facts. Keep fields intact and lists explicitly partial."""
    source = notebook.get("story", {}).get("facts")
    if source is None:
        source = _for_writer(lead.facts or {})
    facts = {}
    packet = {"event": lead.kind, "lead_date": str(lead.date), "facts": facts}
    for key in DESK_FIELDS:
        value = source.get(key)
        if value is None or value == "" or value == [] or value == {}:
            continue
        if key == "big_games" and isinstance(value, list):
            value = [game["result"] for game in value if isinstance(game, dict) and game.get("result")]
        if isinstance(value, list):
            facts[key] = []
            for item in value[:12]:
                facts[key].append(item)
                if len(desk_notes(packet)) > DESK_LIMIT:
                    facts[key].pop()
                    break
            if not facts[key]:
                del facts[key]
        else:
            facts[key] = value
            if len(desk_notes(packet)) > DESK_LIMIT:
                del facts[key]
    return packet if facts else {}


# 17 Dec 2026: the writer gets the story's notebook, not 940 characters of score and table (tested on the saved Luna
# agent: Camp Nou, the missed chances, the injured regular and the run of form instead of an essay on xG). The notes
# written for the model ("not known here, so say nothing", "Background only") are taken out: they invited writing about
# what is not known. The checker gets the same packet.
HANDED_LIMIT = 18000
HANDED_OUT = {"note", "source", "fixture_id", "facts_as_of", "published_on", "what_we_said", "answers_from_the_archive"}
_META = re.compile(r"\s*(?:[;,]\s*|\()?[^;:()]*\b(?:not known here|say nothing|Background only|this report is|checked against|"
                   r"FM's own|which this game does not count|never tell them|say only these|shot records|the game.s record|imported record)"
                   r"\b[^;()]*\)?", re.I)
_REWORD = ((re.compile(r"\bfrom the archive's last\b", re.I), "over the last"),)
FULL_LOOKUPS = 2  # lookups when the notebook is handed over: the agent spent all 4 with everything in hand


def _handed(value):
    if isinstance(value, dict):
        out = {k: _handed(v) for k, v in value.items() if k not in HANDED_OUT}
        return {k: v for k, v in out.items() if v not in (None, "", [], {})}
    if isinstance(value, list):
        return [v for v in (_handed(x) for x in value) if v not in (None, "", [], {})]
    if isinstance(value, str):
        for pattern, words in _REWORD:
            value = pattern.sub(words, value)
        for sentence in fourth_wall.breaks(value):  # old club biographies: "In the archive universe, ..."
            value = value.replace(sentence, "")
        return _META.sub("", value).strip(" ;,:") or None
    return value


def handed_facts(lead, notebook, evidence):
    """What the writer knows: the story's notebook without the model's notes, the story first; within HANDED_LIMIT the
    replay goes first, then the biggest other sections."""
    packet = {"event": lead.kind, "lead_date": str(lead.date)}
    packet.update({k: v for k, v in _handed(notebook).items() if k not in packet})
    if "story" not in packet and evidence.get("facts"):
        packet["facts"] = evidence["facts"]
    if len(desk_notes(packet)) > HANDED_LIMIT and isinstance(packet.get("match_report"), dict):
        packet["match_report"].pop("replay", None)
    while len(desk_notes(packet)) > HANDED_LIMIT:
        sizes = {k: len(desk_notes(v)) for k, v in packet.items() if k not in ("event", "lead_date", "story", "facts")}
        if not sizes:
            break
        del packet[max(sizes, key=sizes.get)]
    return packet


# 17 Dec 2026, the user: writers "breaking the fourth wall ... the biggest no-no". The papers live inside the football world.
# Only the boundary: how to write stays the writer's and the outlet's (the user: hardcoded writing becomes formula).
IN_WORLD = (
    "You are a journalist inside this football world. Never step out of it: no notes, records, archive, data, sources, "
    "checking or verifying, and no game. A fact you do not have is simply not in the piece. Hard facts come only from what "
    "you know; the rest is yours as long as it contradicts none of it. If the story cannot stand on what you know, return "
    "{\"spike\": \"one line why\"} instead of an article.")


def commission_brief(outlet, writer, lead, published, prominence, cutoff, fixture, evidence, lookups=None):
    """Share the same compact evidence with the reporter and the checker."""
    refs = [r for r in lead.refs if re.fullmatch(r"(?:person|club):[0-9]+|match:[0-9-]+:[0-9]+:[0-9]+", r)]
    if fixture and str(fixture).isdigit():
        refs = [f"match_file fixture {fixture}"] + [r for r in refs if not r.startswith("match:")]
    if lead.kind in {"league_round", "cup_round", "european_nights"}:
        competitions = [r for r in lead.refs if re.fullmatch(r"competition:[0-9]+", r)]
        competitions.extend(f"competition:{n}" for n in lead.facts.get("competition_ids", []) if str(n).isdigit())
        fixtures = [f"match_file fixture {n}" for n in lead.facts.get("fixtures", []) if str(n).isdigit()]
        refs = competitions + fixtures + refs
    reference = " References: " + ", ".join(refs[:6]) + "." if refs else ""
    question = writer.get("angle") or "What matters here, and why now?"
    if lead.kind == "league_round":
        question += " Cover the round, including significant title and relegation developments supported by the table."
    elif lead.kind == "european_nights":
        question += " Cover the country’s clubs across Europe, starting with " + lead.facts.get("priority_competition", "the biggest tie") + "."
    fields = "headline, standfirst, body (plain paragraphs, no byline) and picture (a nameless photo description)"
    if lead.kind == "scouting_follow_up":
        fields += " and verdict on the earlier report (right, early or wrong)"
    return (
        f"{outlet.name}, {published}. Write as {writer['name']}. {_persona(writer)}\n"
        f"Commission for {PROMINENCE[prominence]} ({lead.kind.replace('_', ' ')}, {lead.date})\n"
        f"{lead.headline}\n{question}\n"
        f"What you know, through {cutoff} (lists may be partial): {desk_notes(evidence)}\n"
        "Take these facts as true and use them directly. The fixture date can be later than the lead date. Interest, "
        "rumours and bids are not a completed transfer. The headline and question are the editor's suggestions."
        f"{reference} You may make up to {lookups or writer_answers.LOOKUP_LIMIT} lookups for extra context; they are optional.\n"
        + IN_WORLD +
        f" File in British English as JSON with {fields}."
    )


def write_article(outlet: Outlet, lead: Lead, published: date, prominence: str = "standard", writer: dict | None = None,
                  form: dict | None = None, earlier: list[dict] | None = None, related: list[dict] | None = None,
                  top: bool = False) -> dict:
    """A checked article by one of the outlet's writers (a random one when none is given), in one form:
    headline, standfirst, body, the byline, the model and the notebook it was written from. A ``top`` story (the editor's
    biggest of the cycle) is written with the top stories' model from Settings, when it has a key."""
    if prominence not in PROMINENCE:
        raise StoryError(f"Unknown article length: {prominence}.")
    with db.engines[world_models.BIND].connect() as connection:
        notebook = article_notebook(connection, lead, published)
    cutoff = _as_of(lead, published)
    if earlier:
        earlier = [r for r in earlier if str(r.get("date","")) <= str(cutoff)]
        notebook["earlier_coverage"] = earlier
    own = pundits.columnist_ref(lead)  # a pundit's own memories come only as a_memory_he_may_tell (never the same story twice)
    remembered = memories.for_notebook([r for r in lead.refs if r != own], min(cutoff, lead.date))
    if remembered:
        notebook["what_football_remembers"] = remembered
    days = (published - lead.date).days
    if days > 0:  # 27 Oct 2026: a 29 December game was written as if played on the 1 January edition's day
        notebook["when_it_happened"] = (f"{lead.date:%A %-d %B %Y}, {days} day{'s' if days > 1 else ''} before this edition"
                                        + ("; a round can span several days, each game on its own date" if lead.kind == "league_round" else ""))
    if related:
        notebook["related_stories"] = [r for r in related if str(r.get("date","")) <= str(cutoff)]
    model = get_papers_model()
    if top and (stronger := get_top_model()) and (stronger == ai_settings.LUNA or resolve_ai_api_key(None, model=stronger)):
        model = stronger
    if model != ai_settings.LUNA and lead.kind == "travel_log" and not current_app.config.get("FLASH_ONLY_DRAFTS") and resolve_ai_api_key(None, model=features.TRAVEL_MODEL):  # 23 Nov 2026: the column by DeepSeek Pro
        model = features.TRAVEL_MODEL
    key = resolve_ai_api_key(None, model=model)
    if not key:
        raise StoryError("No API key is set for the papers' AI model chosen in Settings.")
    writer = writer or pick_writer(outlet)
    full_notebook = notebook
    evidence = handed_facts(lead, full_notebook, commission_facts(lead, full_notebook))
    lookups = FULL_LOOKUPS if len(desk_notes(evidence)) > 4000 else writer_answers.LOOKUP_LIMIT
    prompt = commission_brief(outlet, writer, lead, published, prominence, cutoff,
                              (full_notebook.get("match_report") or {}).get("fixture_id"), evidence, lookups)
    notebook = {"desk_records": evidence} if evidence else {}
    messages = [{"role": "user", "content": prompt}]
    if model == ai_settings.LUNA:
        article = _article(luna.write(key, cutoff, messages, notebook, limit=lookups))
    else:
        article = _ask_with_questions(model, key, messages, cutoff, notebook, limit=lookups)
    article = _fact_checked(model, key, prompt, notebook, article, lead, published, full_notebook)
    if text_checks_on():
        article = polished(article)
    if left := fourth_wall.breaks(_all_text(article)):
        fourth_wall.count("spiked")
        raise fourth_wall.Spiked(f"Spiked: it steps outside the football world ({left[0][:90]})")
    if "answers_from_the_archive" in notebook:
        full_notebook["answers_from_the_archive"] = notebook["answers_from_the_archive"]
    if article.get("picture") and not picture_is_clean(article["picture"], full_notebook):
        article.pop("picture")
    return {**article, "byline": writer["name"], "writer_id": writer.get("id"), "model": model, "notebook": full_notebook,
            "marquee": top, "editor_question": writer.get("angle")}


def notebook_has(notebook, key: str) -> bool:
    """Whether a key is anywhere in the notebook (it may sit in a nested part)."""
    if isinstance(notebook, dict):
        return (key in notebook and notebook[key] not in (None, [], "")) or any(notebook_has(v, key) for v in notebook.values())
    if isinstance(notebook, list):
        return any(notebook_has(v, key) for v in notebook)
    return False


# -- the checks after the writing (21 Nov 2026: "Hilgers" said the same sentence twice; headlines came in two cases) --------
_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[\"“‘'A-Z0-9£])")


def _plain(sentence: str) -> str:
    return re.sub(r"[^a-z0-9£ ]", "", sentence.lower()).strip()


def without_repeats(body: str) -> str:
    """The body with any sentence that already came earlier (word for word, case and marks aside) left out."""
    seen: set[str] = set()
    paragraphs = []
    for paragraph in body.split("\n"):
        kept = []
        for sentence in _SENTENCE.split(paragraph):
            plain = _plain(sentence)
            if len(plain) > 30 and plain in seen:
                continue
            seen.add(plain)
            kept.append(sentence)
        paragraphs.append(" ".join(kept))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(paragraphs)).strip()


def sentence_case(headline: str, body: str) -> str:
    """A Title Case headline in sentence case: a capitalised word goes to lower case when the article writes it in lower
    case (so names, which the body capitalises, stay). A headline already in sentence case is left alone."""
    words = headline.split()
    long = [w for w in words[1:] if len(w.strip("“”‘’'\":,.?!")) > 3]
    if not long or sum(w[:1].isupper() for w in long) / len(long) < 0.7:
        return headline
    lower = set(re.findall(r"\b[a-z][a-z'’-]*\b", body))
    out = [words[0]]
    for word in words[1:]:
        core = word.strip("“”‘’'\":,.?!()")
        if core[:1].isupper() and core.lower() in lower and not core.isupper():
            word = word.replace(core, core.lower(), 1)
        out.append(word)
    return " ".join(out)


def polished(article: dict) -> dict:
    """The article after the checks: no repeated sentence, the headline in sentence case."""
    body = without_repeats(article["body"])
    return {**article, "body": body, "headline": sentence_case(article["headline"], body)}


_PERSON_KEYS = ("name", "person", "player", "manager", "scorer")
_PLACE_KEYS = ("club", "team", "home", "away", "ground", "stadium")
_COMMON = {"real", "sporting", "athletic", "atletico", "inter", "united", "city", "town", "county", "national", "royal", "old",
           "new", "young", "saint", "park", "green", "rovers", "wanderers", "stadium", "ground", "the", "club", "football", "fc"}


def _names(value, found: set[str]) -> set[str]:
    """The words a picture must not hold: every full name the notebook gives, each person's surname, each club's or
    ground's first word, leaving out the common ones (a "town" is a fine thing to photograph)."""
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(item, str) and (key in _PERSON_KEYS + _PLACE_KEYS or key.endswith("_name")):
                words = [w.lower() for w in re.findall(r"[^\W\d_]+", item)]
                if not words or len(item) > 80:
                    continue
                found.add(" ".join(words))
                last, first = words[-1], words[0]
                if key in _PERSON_KEYS or key.endswith("_name"):
                    found.add(last)
                else:
                    found.add(first)
            else:
                _names(item, found)
    elif isinstance(value, list):
        for item in value:
            _names(item, found)
    return {name for name in found if name not in _COMMON and len(name) > 2}


def picture_is_clean(picture: str, notebook: dict) -> bool:
    """A picture a model can draw: no digits and no name from the notebook (a name is drawn as a stranger, or as text)."""
    if re.search(r"\d", picture):
        return False
    text = " " + " ".join(re.findall(r"[^\W\d_]+", picture.lower())) + " "
    return not any(f" {name} " in text for name in _names(notebook, set()))


_as_of = editorial_evidence.as_of


def _ask_with_questions(model: str, key: str, messages: list[dict], published: date, notebook: dict, limit=writer_answers.LOOKUP_LIMIT) -> dict:
    """Each filing has its own preview store. Never hold a database connection during generation."""
    previews = writer_answers.WriterAnswers()
    tools = [{"type": "function", "function": {k: v for k, v in spec.items() if k != "type"}}
             for spec in desk_tools.definitions()]

    def answer(name, args):
        def fetch():
            with db.engines[world_models.BIND].connect() as world, db.engine.connect() as library:
                return desk_tools.lookup(Research(world, published, library), name, args)

        try:
            data = previews.ask(name, args, fetch)
        except (ValueError, KeyError, TypeError, IndexError, OverflowError):
            data = {"error": "Check the identifier, date and available sections."}
        encoded = writer_answers.encode(data)
        if data and not (isinstance(data, dict) and data.get("error")):
            notebook.setdefault("answers_from_the_archive", []).append(
                dict(question=name, arguments=args, answer=json.loads(encoded)))
        return encoded

    request = [*messages[:-1], {**messages[-1], "content": messages[-1]["content"] + "\n" + writer_answers.GUIDE}]
    result, _ = request_with_questions(model, key, request, tools, answer, limit, temperature=TEMPERATURE)
    try:
        return _article(result)
    except fourth_wall.Spiked:
        raise
    except StoryError:
        return _ask(model, key, messages + [{"role": "user", "content": "File from your research: " + desk_notes(notebook)}])


# 23 Nov 2026, the user: "my take for inventing details: its permitted as long as it doesn't contradict the facts", and
# then, for all stories: "We are adding meat to a spreadsheet. We can add the meat as long as it doesn't contradict the
# numbers." An added detail the archive cannot check stays; only what contradicts it goes ("Slovan respond before
# half-time" when their goal came on 89 minutes).
def _faults(lead, found: list) -> list:
    """The checker's findings that go back to the writer: contradictions and unsupported editorial claims."""
    return [f for f in found if f.verdict == "wrong" or f.claim.get("kind") in ("pressure", "calendar", "vera")]


def _caps_words(connection, uid: int) -> dict:
    """His caps and international goals as the game's profile has them (23 Nov 2026: the season rows of type 4 are not caps)."""
    found = q.caps_of(connection, [uid]).get(uid)
    if not found or not (found["caps"] or found["u21_caps"]):
        return {}
    if found.get("approximate"):  # no game counters: the season rows' sum, too high where spells overlap (24 Nov 2026)
        return {"caps": f"about {found['caps']}", "international_goals": f"about {found['international_goals']}"}
    return {"caps": found["caps"], "international_goals": found["international_goals"],
            **({"under_21_caps": found["u21_caps"], "under_21_goals": found["u21_goals"]} if found["u21_caps"] else {})}


def _desk_findings(text, notes, day):
    """Catch clear contradictions without treating an incomplete notebook as a list of allowed numbers."""
    for line in re.split(r"(?<=[.!?])\s+|\n+", text):
        if not line.strip():
            continue
        for error in level_score_faults(line) + winner_faults(line, notes):
            yield fact_check.Finding(line.strip(), {"kind": "result"}, "wrong", error)
        if any(int(year) > day.year + 1 for year in re.findall(r"\bin (20\d\d)\b", line, re.I)) and not re.search(
            r"\b(?:will|would|could|might|until|contract|expires?|due|scheduled|planned)\b", line, re.I
        ):
            yield fact_check.Finding(line.strip(), {"kind": "date"}, "wrong", f"The edition is dated {day}.")


_BOUNDARY = re.compile(r'\n|(?<=[.!?])["”’]?(?:[ \t]+|$)')


def _trim_disputes(article, issues, lead):
    """Remove whole sentences even when the checker quoted only the disputed phrase."""
    if not issues:
        return article
    cleaned = dict(article)
    for issue in issues:
        phrase = issue.sentence
        if not phrase or phrase not in _all_text(article):
            raise StoryError("The paper could not locate a disputed claim.")
        if phrase in cleaned["headline"]:
            cleaned["headline"] = getattr(lead, "headline", "")
        for field in ("standfirst", "body"):
            value = cleaned[field]
            while phrase in value:
                start = value.index(phrase)
                end = start + len(phrase)
                a = max((m.end() for m in _BOUNDARY.finditer(value) if m.end() <= start), default=0)
                right = _BOUNDARY.search(value, end)
                b = right.end() if right else len(value)
                value = value[:a] + value[b:]
            cleaned[field] = re.sub(r"\n{3,}", "\n\n", value).strip()
    if not cleaned["headline"] or not cleaned["body"] or any(f.sentence in _all_text(cleaned) for f in issues):
        raise StoryError("No safe headline or body remained after removing unresolved claims from the second draft.")
    cleaned.pop("picture", None)
    return cleaned


def _fact_checked(model: str, key: str, prompt: str, notebook: dict, article: dict, lead, published: date, local=None) -> dict:
    """Combine local and hosted feedback in one revision, then cut remaining disputed sentences."""
    as_of = _as_of(lead, published)
    # the claims are listed by the checker's own hosted model, whatever writes (3 Nov 2026: Gemma 4 on LM Studio listed too
    # few and let three wrong weekdays through); without its key, the writer's model lists them
    check_model = get_checker_model()
    check_key = resolve_ai_api_key(None, model=check_model)

    case = vera_memory.Case() if check_model == ai_settings.VERA else None

    def review(draft):
        text = _all_text(draft)
        notes = {**(local or {}), **notebook}
        findings = list(_desk_findings(text, notes, as_of))
        findings += [fact_check.Finding(s, {"kind": "fourth_wall"}, "wrong", fourth_wall.FIX) for s in fourth_wall.breaks(text)]
        if copied_text(text, notes):
            for paragraph in text.splitlines():
                if copied_text(paragraph, notes):
                    findings.append(fact_check.Finding(paragraph, {"kind": "copy"}, "wrong", "Rewrite copied prose."))
        if check_model == ai_settings.VERA:
            findings.extend(vera.check(check_key, as_of, text, notebook, case=case))
        else:
            findings.extend(editorial_evidence.review(text, local or notebook))
            reader, token = (check_model, check_key) if check_key else (model, key)
            claims = fact_check.claims(reader, token, text, notebook)
            with db.engines[world_models.BIND].connect() as connection:
                checker = fact_check.Checker(connection, as_of, _game(connection, lead))
                findings.extend(editorial_evidence.model_checks(checker, claims, text, notebook))
        return _faults(lead, fact_check.problems(findings))

    found = review(article)
    if not found:
        return article
    if any(f.claim.get("kind") == "fourth_wall" for f in found):
        fourth_wall.count("rewritten")
    for f in found:
        current_app.logger.info("fact check: %s %r %s", f.verdict, f.sentence[:120], f.truth[:300])
    messages = [{"role": "system", "content": prompt}, {"role": "user", "content": desk_notes(notebook)},
                {"role": "assistant", "content": json.dumps(article, ensure_ascii=False)},
                {"role": "user", "content": fact_check.fix_note(found)}]
    if check_model == ai_settings.VERA:
        messages[-1]["content"] += (" Remove unsupported assertions completely. Check any dependent claims "
                                    "affected by each change, including the headline and standfirst. Avoid new facts.")
    try:
        fixed = _revise(model, key, messages, as_of, notebook)
    except fourth_wall.Spiked:
        raise
    except StoryError:
        current_app.logger.warning("Revision unavailable. Trimming the reviewed original.")
        return _trim_disputes(article, found, lead)
    if _all_text(fixed) == _all_text(article) and check_model == ai_settings.VERA:
        return _trim_disputes(fixed, found, lead)
    reviewed = review(fixed)
    # A name alone can survive a correction ("Allen scored" becomes "Allen watched").
    before = set(re.split(r"(?<=[.!?])\s+|\n+", _all_text(article)))
    same = before.intersection(re.split(r"(?<=[.!?])\s+|\n+", _all_text(fixed)))
    unchanged = [f for f in found if f.sentence and any(f.sentence in line for line in same)]
    left = fact_check.problems(reviewed + unchanged)
    try:
        return _trim_disputes(fixed, left, lead)
    except StoryError:
        if any(f.claim.get("kind") == "fourth_wall" for f in left):  # nothing stood once the breaks were cut
            fourth_wall.count("spiked")
            raise fourth_wall.Spiked("Spiked: it could not be filed inside the football world") from None
        raise


def _game(connection, lead) -> dict | None:
    """The one game this article reports."""
    ref = editorial_evidence.fixture_ref(lead)
    if not ref:
        return None
    try:
        _, day, home, away = ref.split(":")[:4]
        rows = connection.exec_driver_sql("select id from fixtures where date like ? and home_uid = ? and away_uid = ? limit 1",
                                          (f"{day}%", int(home), int(away))).fetchall()
    except ValueError:
        return None
    return {"id": rows[0][0]} if rows else None


def _revise(model, key, messages, day, notebook):
    research = {k: v for k, v in notebook.items() if k != "desk_records"}
    messages = [messages[0], {"role": "user", "content": "Your research\n" + desk_notes(research)}, *messages[-2:]]
    messages[-1] = {**messages[-1], "content": messages[-1]["content"] +
                    " File now using only what you know and the corrections. No more lookups."}
    if model == ai_settings.LUNA:
        return _article(luna.write(key, day, messages, notebook))
    if model.lower().startswith("omlx:qwen"):
        return _article(request_with_questions(model, key, messages, [], None, 0, temperature=TEMPERATURE)[0])
    return _ask(model, key, messages)


def _ask(model: str, key: str, messages: list[dict]) -> dict:
    """One filing attempt. Never silently commission another rewrite."""
    return _article(request_json(model, key, messages, temperature=TEMPERATURE))


VERDICTS = ("right", "early", "wrong")


def _article(answer: dict) -> dict:
    if isinstance(answer, dict) and answer.get("spike") and not answer.get("body"):
        fourth_wall.count("spiked")
        raise fourth_wall.Spiked(f"Spiked by the writer: {str(answer['spike'])[:160]}")
    article = {key: str(answer.get(key) or "").strip() for key in ("headline", "standfirst", "body")}
    if not article["headline"] or not article["body"]:
        raise StoryError("The AI model's answer had no headline or no body.")
    picture = " ".join(str(answer.get("picture") or "").split())
    if 20 <= len(picture) <= PICTURE_MAX:
        article["picture"] = picture
    verdict = str(answer.get("verdict") or "").strip().lower()
    if verdict in VERDICTS:  # a scouting follow-up's call on the paper's own report
        article["verdict"] = verdict
    return article


def _all_text(article: dict) -> str:
    return "\n".join((article["headline"], article["standfirst"], article["body"]))
