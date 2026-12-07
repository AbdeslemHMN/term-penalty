"""Selectable commentary packs (classic, toxic, dramatic) for Terminal Penalty Shootout."""

from __future__ import annotations

from typing import Final

VALID_VIBES: Final[tuple[str, ...]] = ("classic", "toxic", "dramatic")

# Each vibe maps commentary_tag -> (message, rich_style)
COMMENTARY_PACKS: Final[dict[str, dict[str, tuple[str, str]]]] = {
    "classic": {
        "placement_goal": (
            "Ice cold! Tucked neatly into the corner — the keeper had no chance!",
            "bold green",
        ),
        "placement_goal_beaten_height": (
            "Right side, wrong height! Placed cleanly past the outstretched fingertips!",
            "bold green",
        ),
        "placement_saved_exact": (
            "READ LIKE A BOOK! The keeper guessed the exact corner and smothers it!",
            "bold red",
        ),
        "placement_saved_dive": (
            "FINGERTIP SAVE! Full-stretch acrobatic stop to claw it away!",
            "bold red",
        ),
        "placement_miss_over": (
            "Skied it! Tried to be too fine and sent it sailing into the stands!",
            "bold red",
        ),
        "placement_post": (
            "CLANG! Off the woodwork and out — agonizingly close!",
            "bold yellow",
        ),
        "power_goal": (
            "TOP-BINS ROCKET! An absolute thunderbolt rips into the back of the net!",
            "bold green",
        ),
        "power_goal_overpowered": (
            "SHEER POWER! The keeper got a hand to it, but the rocket blew right through!",
            "bold green",
        ),
        "power_saved": (
            "WHAT A STOP! Strong wrists stand firm against a ferocious strike!",
            "bold red",
        ),
        "power_miss_over": (
            "ROW Z! Blasted wildly over the crossbar into orbit!",
            "bold red",
        ),
        "power_post": (
            "RATTLES THE FRAME! The woodwork is still shaking from that cannonball!",
            "bold yellow",
        ),
        "panenka_goal_cheeky": (
            "OH, THE AUDACITY! A silky Panenka dinked down the middle as the keeper flies past!",
            "bold magenta",
        ),
        "panenka_goal_lucky": (
            "Somehow sneaks in! The keeper stayed home but couldn't quite scoop the chip!",
            "bold green",
        ),
        "panenka_saved_embarrassing": (
            "PANENKA HUMILIATION! The keeper doesn't even flinch and catches it with ease!",
            "bold red",
        ),
        "panenka_miss_over": (
            "TOO MUCH LOFT! Chipped it right over the crossbar — red faces all around!",
            "bold red",
        ),
        "panenka_post": (
            "OFF THE BAR! The cheeky chip kisses the crossbar and bounces clear!",
            "bold yellow",
        ),
        "bandit_read_streak_3": (
            "THREE IN A ROW! The Bandit AI has completely downloaded your shooting pattern!",
            "bold magenta",
        ),
    },
    "toxic": {
        "placement_goal": (
            "Keeper dived to the wrong postcode. Free goal.",
            "bold green",
        ),
        "placement_goal_beaten_height": (
            "Right side, T-Rex arms. Should've jumped, buddy.",
            "bold green",
        ),
        "placement_saved_exact": (
            "Telegraphed from last Tuesday. Keeper practically yawned catching that.",
            "bold red",
        ),
        "placement_saved_dive": (
            "Robbed! That weak tap-in deserved to get pawed away.",
            "bold red",
        ),
        "placement_miss_over": (
            "Aimed for the corner flag? Truly inspiring Sunday League technique.",
            "bold red",
        ),
        "placement_post": (
            "DOINK! The post just did more defending than the keeper.",
            "bold yellow",
        ),
        "power_goal": (
            "Net's filing a restraining order after that absolute missile.",
            "bold green",
        ),
        "power_goal_overpowered": (
            "Keeper had paper hands. Straight through the gloves — embarrassing.",
            "bold green",
        ),
        "power_saved": (
            "All power, zero brain. Keeper ate that thunderbolt for breakfast.",
            "bold red",
        ),
        "power_miss_over": (
            "NASA just called — your Power shot entered low Earth orbit. Unplug your keyboard.",
            "bold red",
        ),
        "power_post": (
            "Congrats, you nearly broke the crossbar and still got zero goals.",
            "bold yellow",
        ),
        "panenka_goal_cheeky": (
            "Disrespectful. Keeper just got sent to the shadow realm by a 2 mph chip.",
            "bold magenta",
        ),
        "panenka_goal_lucky": (
            "Ugly, lucky, undeserved — counts anyway.",
            "bold green",
        ),
        "panenka_saved_embarrassing": (
            "BRO THOUGHT HE WAS PIRLO. Delete the game immediately — keeper caught it standing still!",
            "bold red",
        ),
        "panenka_miss_over": (
            "You chipped a Panenka OVER the bar?! That's going straight on the blooper reel forever.",
            "bold red",
        ),
        "panenka_post": (
            "Tried to get cute with a Panenka and clanked the bar. Peak clownery.",
            "bold yellow",
        ),
        "bandit_read_streak_3": (
            "3 READS IN A ROW! A 50-line Python bandit owns your entire brain rent-free!",
            "bold magenta",
        ),
    },
    "dramatic": {
        "placement_goal": (
            "PERFECTION UNDER PRESSURE! The stadium erupts as it nestles into the side netting!",
            "bold green",
        ),
        "placement_goal_beaten_height": (
            "BY THE FINEST OF MARGINS! Millimeters beyond the desperate fingertips — IT'S IN!",
            "bold green",
        ),
        "placement_saved_exact": (
            "DESTINY DENIED! A psychic leap to the exact corner — HEROIC GOALKEEPING!",
            "bold red",
        ),
        "placement_saved_dive": (
            "MIRACLE AT FULL STRETCH! Fingertips of steel defy gravity to keep hope alive!",
            "bold red",
        ),
        "placement_miss_over": (
            "HEARTBREAK! The weight of the moment sends it agonizingly over the bar!",
            "bold red",
        ),
        "placement_post": (
            "CRUEL, CRUEL WOODWORK! The thunderous clang echoes across a stunned arena!",
            "bold yellow",
        ),
        "power_goal": (
            "A STRIKE FROM THE GODS! Pure lightning tears through the night sky into the top corner!",
            "bold green",
        ),
        "power_goal_overpowered": (
            "UNSTOPPABLE FORCE! Even the keeper's gloves could not tame that volcanic blast!",
            "bold green",
        ),
        "power_saved": (
            "TITANIC INTERVENTION! Standing tall against a hurricane and turning it aside!",
            "bold red",
        ),
        "power_miss_over": (
            "OH, THE TRAGEDY! Unleashed with fury, but it sails into the heavens above!",
            "bold red",
        ),
        "power_post": (
            "THE VERY EARTH TREMBLES! A cannonball off the frame leaves 60,000 fans breathless!",
            "bold yellow",
        ),
        "panenka_goal_cheeky": (
            "ICE IN THE VEINS! Time stands still as the feathered chip floats home in slow motion!",
            "bold magenta",
        ),
        "panenka_goal_lucky": (
            "FORTUNE FAVORS THE BOLD! It somehow slips over the line — pure theater!",
            "bold green",
        ),
        "panenka_saved_embarrassing": (
            "HUBRIS PUNISHED! The gamble backfires catastrophically as the keeper stands unmoved!",
            "bold red",
        ),
        "panenka_miss_over": (
            "TOO CLOSE TO THE SUN! The delicate chip floats over the bar in devastating silence!",
            "bold red",
        ),
        "panenka_post": (
            "DRAMA UNBELIEVABLE! The Panenka kisses the crossbar and breaks a thousand hearts!",
            "bold yellow",
        ),
        "bandit_read_streak_3": (
            "A MIND-READING MASTERCLASS! Three consecutive reads — the Bandit AI has cracked the code!",
            "bold magenta",
        ),
    },
}


def get_commentary(
    tag: str,
    vibe: str = "classic",
    *,
    bandit_read_streak: int = 0,
) -> tuple[str, str]:
    """Return (message, rich_style) for a commentary tag and vibe.

    If ``bandit_read_streak >= 3`` and the shot was saved/read, overrides with
    the special 3-in-a-row Bandit AI roast for the active vibe.
    """
    pack = COMMENTARY_PACKS.get(vibe, COMMENTARY_PACKS["classic"])
    if bandit_read_streak >= 3 and "saved" in tag:
        return pack["bandit_read_streak_3"]
    return pack.get(tag, (f"Play resolved ({tag}).", "white"))
