"""Knowledge base for the Complete Numerology Blueprint.

Deterministic text keyed on computed numbers. The preview draws from this
directly (no LLM); the paid report uses it as LLM-prompt context and as
fallback when the LLM is off or fails. Every string is plain text
(no HTML, no markdown) so renderers own all formatting.

Sections:
  ARCHETYPES         per-Mulank archetype name + tagline + preview snippet
  STRENGTHS          per-number hidden-strength text (for preview section C)
  CAREER_INSIGHTS    per-Mulank career personality one-liner (preview section E)
  NAMANK_TRAITS      per-Namank-number interpretation
  COMPOUND_MEANINGS  two-digit compound-number interpretations (Chaldean)
  LO_SHU_MISSING     what a missing digit means in the Lo Shu Grid
  LO_SHU_REPEATED    what a repeated digit means
  LO_SHU_PLANES      plane interpretations (mental/emotional/practical/thought/will/action)
  MONTHLY_THEMES     personal-month 1-9 themes
  YEAR_THEMES        personal-year 1-9 extended themes (richer than mulank_bank Y)
  INTERPLAY_LABELS   overall harmony labels for the three-number dynamic
"""

# ======================================================================== #
# Archetypes — one per Mulank (1-9)
# ======================================================================== #

ARCHETYPES = {
    1: {
        "name": "The Trailblazer",
        "tagline": "Born to lead, wired to initiate",
        "preview": "You carry the energy of new beginnings. Independent, ambitious "
                   "and driven by a need to create something from nothing, you are "
                   "most alive when charting your own course.",
    },
    2: {
        "name": "The Harmoniser",
        "tagline": "Strength through sensitivity and partnership",
        "preview": "You read rooms, moods and silences better than most. Your "
                   "greatest power lies in bringing people together and finding the "
                   "middle ground where others see only conflict.",
    },
    3: {
        "name": "The Expressive",
        "tagline": "Creativity as a way of living",
        "preview": "Ideas come to you faster than you can act on them. Joyful, "
                   "articulate and magnetic, you light up spaces — and your best "
                   "work happens when self-expression meets discipline.",
    },
    4: {
        "name": "The Architect",
        "tagline": "Builder of lasting foundations",
        "preview": "You think in systems, not shortcuts. Patient, methodical and "
                   "quietly relentless, you are the one who turns ambitious plans "
                   "into real, tangible structures that stand the test of time.",
    },
    5: {
        "name": "The Explorer",
        "tagline": "Freedom is your fuel",
        "preview": "Routine is your kryptonite and change is your comfort zone. "
                   "Quick-witted, adaptable and endlessly curious, you thrive when "
                   "life keeps moving and new doors keep opening.",
    },
    6: {
        "name": "The Nurturer",
        "tagline": "Love, responsibility and quiet devotion",
        "preview": "Home, family and close bonds are your anchor. You carry a deep "
                   "sense of duty toward the people you love, and your warmth makes "
                   "others feel safe enough to be themselves around you.",
    },
    7: {
        "name": "The Seeker",
        "tagline": "The mind that looks beneath the surface",
        "preview": "You need to understand why, not just what. Introspective, "
                   "analytical and drawn to deeper truths, you do your best thinking "
                   "alone — and your insights often surprise those around you.",
    },
    8: {
        "name": "The Powerhouse",
        "tagline": "Ambition with the stamina to match",
        "preview": "You think big and you play the long game. Authority, material "
                   "achievement and legacy matter to you — not for show, but because "
                   "you believe in building something that lasts.",
    },
    9: {
        "name": "The Visionary",
        "tagline": "The bigger picture, always",
        "preview": "You feel things deeply and think broadly. Idealistic, generous "
                   "and naturally magnetic, you are drawn to causes larger than "
                   "yourself — and others are drawn to follow you.",
    },
}


# ======================================================================== #
# Hidden strengths — keyed on number (used for Bhagyank or Namank insight)
# ======================================================================== #

STRENGTHS = {
    1: "An instinct for taking initiative when everyone else is still weighing options.",
    2: "The ability to notice what others overlook — subtle cues, unspoken needs, the quiet undercurrents in a group.",
    3: "A natural gift for turning complex ideas into words, images or stories that people actually remember.",
    4: "The patience to stay with a problem long after others have moved on — and the discipline to solve it.",
    5: "An unusual ability to reinvent yourself, pivot fast and land on your feet in unfamiliar situations.",
    6: "A quiet authority that comes from genuine care — people trust your judgement because they trust your intent.",
    7: "A depth of perception that lets you see patterns others miss, especially when you give yourself space to think.",
    8: "A resilience under pressure that only gets stronger the higher the stakes — you are built for real challenges.",
    9: "A breadth of empathy that lets you connect across differences — people feel understood around you without knowing why.",
}


# ======================================================================== #
# Career insights — per Mulank, one sentence for preview
# ======================================================================== #

CAREER_INSIGHTS = {
    1: "You perform best in roles where you can set direction, make decisions independently and see your ideas take shape without waiting for consensus.",
    2: "You excel in roles that need diplomacy, collaboration and an eye for detail — think mediation, partnerships, advisory work or creative teamwork.",
    3: "Your ideal work lets you create, communicate or perform — writing, design, media, teaching or anything where self-expression is the product.",
    4: "You are built for work that rewards precision, follow-through and long-term planning — engineering, finance, operations or skilled trades.",
    5: "You thrive in fast-moving roles that demand quick thinking and adaptability — sales, travel, media, consulting or entrepreneurship.",
    6: "Your calling is work that serves others — healthcare, education, interior design, hospitality or any field where care is the competitive edge.",
    7: "You do your best work in research, analysis, technology, writing or any role where deep independent thinking is valued over loud presence.",
    8: "You are drawn to leadership, management, real estate, law or large-scale operations where you can shape outcomes and build something substantial.",
    9: "You belong in work that serves a wider purpose — social impact, the arts, humanitarian efforts, law or public-facing leadership that inspires others.",
}


# ======================================================================== #
# Namank (name number) traits — per number
# ======================================================================== #

NAMANK_TRAITS = {
    1: {
        "trait": "Leadership imprint",
        "text": "Your name carries the vibration of independence and initiative. "
                "It reinforces your ability to stand out, take charge and be "
                "recognised as an individual rather than part of a group.",
    },
    2: {
        "trait": "Diplomatic imprint",
        "text": "Your name vibrates with cooperation and sensitivity. It amplifies "
                "your relational intelligence and draws situations where partnership, "
                "patience and tact matter most.",
    },
    3: {
        "trait": "Creative imprint",
        "text": "Your name carries the vibration of expression and joy. It draws "
                "attention to your words, ideas and creative output — and attracts "
                "social opportunities.",
    },
    4: {
        "trait": "Stability imprint",
        "text": "Your name vibrates with discipline and structure. It grounds your "
                "efforts and attracts situations that reward persistence, careful "
                "planning and hard work.",
    },
    5: {
        "trait": "Freedom imprint",
        "text": "Your name carries the vibration of change and versatility. It draws "
                "movement, travel and variety into your life — and amplifies your "
                "ability to adapt.",
    },
    6: {
        "trait": "Nurturing imprint",
        "text": "Your name vibrates with love, responsibility and service. It draws "
                "domestic and family situations to the foreground and strengthens your "
                "role as a caregiver or guide.",
    },
    7: {
        "trait": "Analytical imprint",
        "text": "Your name carries the vibration of introspection and depth. It "
                "amplifies your need for solitude, research and inner understanding — "
                "and draws situations that reward careful thought.",
    },
    8: {
        "trait": "Authority imprint",
        "text": "Your name vibrates with power and material focus. It strengthens "
                "your drive toward achievement, financial goals and positions of "
                "responsibility.",
    },
    9: {
        "trait": "Humanitarian imprint",
        "text": "Your name carries the vibration of compassion and broad vision. It "
                "draws you toward causes larger than yourself and amplifies your "
                "influence across groups and communities.",
    },
}


# ======================================================================== #
# Compound number interpretations (Chaldean tradition)
# Only the numbers likely to appear as Mulank (10-29), Bhagyank (1-45ish)
# and Namank compounds are included. Interpretations are brief and
# non-prescriptive — the LLM expands them in the paid report.
# ======================================================================== #

COMPOUND_MEANINGS = {
    10: ("The Wheel of Fortune",
         "A number of rise and fall. It carries strong leadership potential "
         "with cycles of sudden change — the key is staying grounded through "
         "both the highs and the transitions."),
    11: ("The Lion",
         "A number of hidden strength and courage. It carries intense inner "
         "conviction and the ability to overcome fears that would stop others."),
    12: ("The Sacrifice",
         "A number that often brings learning through unexpected reversals. "
         "It teaches adaptability and the wisdom of letting go of rigid plans."),
    13: ("The Transformation",
         "A number of power through change. Far from unlucky, it carries the "
         "ability to rebuild, reinvent and emerge stronger from disruption."),
    14: ("The Movement",
         "A number of risk, travel and media. It brings opportunities through "
         "change and communication — restlessness is the price, adaptability the reward."),
    15: ("The Magnetism",
         "A number of charm, persuasion and artistic ability. It draws people "
         "and opportunities — the challenge is using that influence responsibly."),
    16: ("The Tower",
         "A number of sudden insight that breaks old structures. Plans built "
         "on weak foundations are tested — what survives is genuine."),
    17: ("The Star",
         "A number of hope, spiritual awareness and lasting legacy. It carries "
         "a quiet confidence that attracts recognition over time."),
    18: ("The Conflict",
         "A number of internal battles between material and idealistic drives. "
         "The resolution lies in aligning ambition with a larger purpose."),
    19: ("The Prince of Heaven",
         "A number of success through personal effort. It promises recognition "
         "and achievement for those willing to stand on their own merit."),
    20: ("The Awakening",
         "A number of delayed recognition. Plans mature slowly but the eventual "
         "outcome often exceeds what was originally imagined."),
    21: ("The Crown",
         "A number of advancement, honour and success in public life. It carries "
         "a natural authority and the capacity to earn trust."),
    22: ("The Illusion",
         "A number that tests judgement. It brings vivid dreams and plans but "
         "demands discernment about which ones are worth pursuing."),
    23: ("The Royal Star",
         "A number of protection and promise. It carries strong support from "
         "circumstances and people — often considered one of the most fortunate compounds."),
    24: ("The Love",
         "A number of affection, partnership and creative abundance. It brings "
         "gains through collaboration and genuine connection with others."),
    25: ("The Strength Through Trial",
         "A number that earns wisdom the hard way. Early obstacles build a "
         "depth of character that becomes an unmistakable authority later."),
    26: ("The Partnerships",
         "A number of risk in partnerships and joint ventures. It rewards those "
         "who choose collaborators carefully and maintain clear boundaries."),
    27: ("The Sceptre",
         "A number of authority earned through creative or intellectual work. "
         "It carries a command that comes from expertise, not from title."),
    28: ("The Trusting Nature",
         "A number that carries both ambition and vulnerability. Legal or "
         "partnership matters require extra care and clear agreements."),
    29: ("The Grace Under Pressure",
         "A number of extremes and deep emotional intelligence. It demands "
         "finding inner balance before external success can stabilise."),
    30: ("The Loner's Reward",
         "A number of sharp intellect and self-sufficiency. It favours "
         "independent pursuits where original thinking is valued."),
    31: ("The Hermit",
         "A number of solitary achievement. Success comes through depth of "
         "focus rather than breadth of connections."),
    32: ("The Communicator",
         "A number of magnetic speech and social influence. It draws "
         "opportunities through words, media or public presence."),
    33: ("The Brilliance",
         "A number of creative and intellectual intensity. It carries the "
         "ability to master complex subjects and teach them simply."),
    34: ("The Slow Builder",
         "A number of late-blooming achievement. What takes longer to build "
         "often proves more durable than quick wins."),
    35: ("The Resourceful Mind",
         "A number of clever problem-solving and commercial instinct. It "
         "favours trade, negotiation and finding value where others see none."),
    36: ("The Humanitarian",
         "A number of wide influence and creative contribution. It draws "
         "recognition for work that serves or inspires a broader community."),
    37: ("The Family's Strength",
         "A number of deep personal bonds and loyal partnerships. Success is "
         "built through trust, and the inner circle matters more than the crowd."),
    38: ("The Hard Worker",
         "A number of achievement through sheer effort. Recognition follows "
         "persistence — shortcuts are not favoured here."),
    39: ("The Dramatic Life",
         "A number of intensity and creative fire. Life moves in bold strokes, "
         "and the challenge is channelling passion into lasting work."),
    40: ("The Organiser",
         "A number of systems thinking and practical ambition. It favours roles "
         "where structure, planning and execution matter."),
    41: ("The Quiet Ambition",
         "A number of steady upward movement. It favours those who build "
         "reputations quietly rather than seeking the spotlight."),
    42: ("The Networker",
         "A number of social intelligence and strategic connection. Progress "
         "comes through the people you know and the value you offer them."),
    43: ("The Reversal",
         "A number that tests through sudden change. The strength it builds "
         "is the ability to pivot without losing direction."),
    44: ("The Material Master",
         "A number of financial acumen and physical endurance. It favours "
         "businesses and roles built on tangible, measurable outcomes."),
    45: ("The Strategist",
         "A number of sharp intellect combined with courage. It favours bold "
         "decisions backed by careful analysis."),
}


# ======================================================================== #
# Lo Shu Grid — missing, repeated and plane interpretations
# ======================================================================== #

LO_SHU_MISSING = {
    1: "Communication and self-expression may need conscious effort. Building confidence in voicing your ideas strengthens this area.",
    2: "Sensitivity to others does not come automatically. Developing empathy and patience in relationships is a growth area.",
    3: "Imagination and creative expression may feel underdeveloped. Engaging with art, writing or storytelling can unlock this potential.",
    4: "Organisation and systematic thinking may not be your first instinct. Developing routines and structures serves you well.",
    5: "Adapting to change and stepping out of comfort zones may feel harder. Deliberately seeking new experiences broadens your range.",
    6: "Domestic responsibility and nurturing may not come naturally. Building awareness of family dynamics and emotional care is a growth edge.",
    7: "Introspection and analytical depth may need deliberate cultivation. Setting aside quiet time for reflection strengthens decision-making.",
    8: "Financial planning and material ambition may not be instinctive. Developing a practical relationship with money and goals helps.",
    9: "Big-picture thinking and humanitarian concern may need conscious development. Connecting your work to a larger purpose adds meaning.",
}

LO_SHU_REPEATED = {
    1: "Strong communication skills and self-confidence. Multiple 1s amplify your ability to express yourself and stand your ground.",
    2: "Heightened emotional sensitivity and intuition. Multiple 2s make you exceptionally perceptive about others, though it can feel overwhelming at times.",
    3: "Vivid imagination and creative energy. Multiple 3s drive artistic or inventive tendencies — channelling them is the key.",
    4: "Exceptional organisational ability and work ethic. Multiple 4s make you thorough and dependable, sometimes to the point of rigidity.",
    5: "Intense restlessness and love of freedom. Multiple 5s amplify your need for variety and can make routine feel suffocating.",
    6: "Deep domestic and family orientation. Multiple 6s strengthen your nurturing instincts and sense of responsibility toward loved ones.",
    7: "Strong analytical and spiritual inclination. Multiple 7s deepen your need for solitude and understanding, sometimes at the cost of social ease.",
    8: "Powerful ambition and material drive. Multiple 8s amplify your capacity for large-scale achievement and financial focus.",
    9: "Intense idealism and emotional depth. Multiple 9s give you a broad humanitarian outlook and strong convictions.",
}

LO_SHU_PLANES = {
    "mental": {
        "active": "Your Mental Plane is fully active — you think clearly, plan effectively and have strong intellectual capacity.",
        "inactive": "Your Mental Plane has gaps, which means structured thinking and planning benefit from deliberate practice.",
    },
    "emotional": {
        "active": "Your Emotional Plane is fully active — you feel deeply, understand others intuitively and form strong bonds.",
        "inactive": "Your Emotional Plane has gaps, which means emotional awareness and empathy may need conscious cultivation.",
    },
    "practical": {
        "active": "Your Practical Plane is fully active — you are grounded, capable with money and effective at turning ideas into action.",
        "inactive": "Your Practical Plane has gaps, which means material organisation and hands-on execution benefit from focused effort.",
    },
    "thought": {
        "active": "Your Thought Plane is fully active — you generate ideas naturally and have strong analytical instincts.",
        "inactive": "Your Thought Plane has gaps, which means original thinking and idea generation benefit from deliberate brainstorming.",
    },
    "will": {
        "active": "Your Will Plane is fully active — you have the determination and persistence to see things through to completion.",
        "inactive": "Your Will Plane has gaps, which means following through on commitments and long-term goals benefits from structure.",
    },
    "action": {
        "active": "Your Action Plane is fully active — you move from decision to execution without hesitation.",
        "inactive": "Your Action Plane has gaps, which means translating plans into concrete steps benefits from accountability.",
    },
}


# ======================================================================== #
# Personal month themes (1-9)
# ======================================================================== #

MONTHLY_THEMES = {
    1: {
        "theme": "New Beginnings",
        "text": "A month for starting fresh — new projects, new conversations, new directions. Take initiative; "
                "the energy supports independent action.",
    },
    2: {
        "theme": "Patience & Partnerships",
        "text": "A month for cooperation, patience and paying attention to details. Progress happens through "
                "listening and collaboration, not force.",
    },
    3: {
        "theme": "Expression & Creativity",
        "text": "A month for social energy, creative projects and putting your ideas out into the world. "
                "Communication flows naturally now.",
    },
    4: {
        "theme": "Foundation & Discipline",
        "text": "A month for hard work, planning and building structures. Not glamorous, but what you lay down "
                "now holds the weight of what comes next.",
    },
    5: {
        "theme": "Change & Freedom",
        "text": "A month of movement, variety and unexpected opportunities. Stay flexible, say yes to new "
                "experiences and avoid locking yourself into rigid plans.",
    },
    6: {
        "theme": "Home & Responsibility",
        "text": "A month focused on family, home and close relationships. Responsibilities may increase, "
                "but so does the warmth and meaning in your personal life.",
    },
    7: {
        "theme": "Reflection & Inner Work",
        "text": "A month for stepping back, thinking deeply and working on yourself. Solitude is productive "
                "now — answers come from within, not from the crowd.",
    },
    8: {
        "theme": "Achievement & Authority",
        "text": "A month of ambition, recognition and financial focus. Put your effort into goals that matter — "
                "the energy supports tangible, material progress.",
    },
    9: {
        "theme": "Completion & Release",
        "text": "A month for finishing what you started, clearing old commitments and making space. Generosity "
                "and compassion bring unexpected rewards.",
    },
}


# ======================================================================== #
# Personal year themes — extended (richer than the mulank_bank Y entries)
# ======================================================================== #

YEAR_THEMES = {
    1: {
        "theme": "New Cycle Begins",
        "text": "This is year one of a fresh nine-year cycle. Seeds planted now — new ventures, decisions, "
                "directions — set the tone for the years ahead. Independence and initiative are favoured.",
        "focus": "Start what matters. Take the first step without waiting for perfect conditions.",
    },
    2: {
        "theme": "Patience & Connection",
        "text": "A year of cooperation, waiting and building relationships. Things planted last year need "
                "time to root. Partnerships, both personal and professional, deepen.",
        "focus": "Listen more than you speak. The right alliances form now.",
    },
    3: {
        "theme": "Expression & Growth",
        "text": "Energy expands, social life picks up and creative projects gain momentum. Self-expression "
                "is the engine — write, speak, create, share.",
        "focus": "Put your ideas out into the world. Visibility matters this year.",
    },
    4: {
        "theme": "Hard Work & Structure",
        "text": "A year for building foundations: discipline, organisation, sustained effort. It can feel slow, "
                "but the structures you lay now carry the weight of everything that follows.",
        "focus": "Do the unglamorous work. Systems, plans and routines pay off.",
    },
    5: {
        "theme": "Change & Freedom",
        "text": "A dynamic year of movement, travel, new experiences and unexpected turns. The old structures "
                "loosen and new possibilities open. Flexibility is your greatest asset.",
        "focus": "Say yes to what is new. Avoid clinging to what has already served its purpose.",
    },
    6: {
        "theme": "Responsibility & Love",
        "text": "A year centred on home, family and close relationships. Domestic responsibilities grow but "
                "so does the depth of connection. Decisions about commitment often happen this year.",
        "focus": "Show up for the people who matter. What you give now returns in full.",
    },
    7: {
        "theme": "Reflection & Inner Growth",
        "text": "A quieter, more introspective year. External progress may slow while inner understanding "
                "deepens. Research, study, solitude and spiritual inquiry are strongly favoured.",
        "focus": "Go inward. The clarity you find now guides the next two years.",
    },
    8: {
        "theme": "Power & Achievement",
        "text": "The harvest year of the cycle. Effort invested in earlier years comes to fruition. Financial "
                "matters, career advancement and recognition are all in play.",
        "focus": "Claim what you have earned. This is the year to consolidate and build authority.",
    },
    9: {
        "theme": "Completion & Release",
        "text": "The closing year of the cycle. What no longer serves you falls away — relationships, habits, "
                "projects. It is a year for letting go, forgiving and clearing the ground for the cycle ahead.",
        "focus": "Finish, release, give back. Do not start anything new that you want to last.",
    },
}


# ======================================================================== #
# Three-number interplay labels
# ======================================================================== #

INTERPLAY_LABELS = {
    "harmonious": {
        "label": "Aligned",
        "text": "Your three core numbers work together naturally. The energies of your birth day, "
                "life path and name reinforce each other, creating consistency between who you are, "
                "where life takes you and how the world perceives you.",
    },
    "mixed": {
        "label": "Dynamic",
        "text": "Your three core numbers carry a mix of complementary and contrasting energies. "
                "This creates a richer, more layered personality — you have range, but may sometimes "
                "feel pulled in different directions.",
    },
    "challenging": {
        "label": "Contrasting",
        "text": "Your three core numbers carry distinctly different energies that create internal "
                "tension. This is not a flaw — it drives growth, forces adaptability and often "
                "produces people with unusual depth and resilience.",
    },
}


# ======================================================================== #
# Locked chapter teasers for the preview (section G)
# ======================================================================== #

CHAPTER_TEASERS = [
    {"title": "Personality Portrait", "teaser": "The full picture of who you are — not just your number, but how all three numbers shape your character."},
    {"title": "Career & Working Style", "teaser": "How you think, decide and perform under pressure — and which professional paths play to your strengths."},
    {"title": "Wealth & Money Patterns", "teaser": "Your natural relationship with money, earning patterns and the financial habits that serve you best."},
    {"title": "Relationships & Bonds", "teaser": "How you love, what you need in a partner and the patterns that repeat across your closest relationships."},
    {"title": "Your Name Decoded", "teaser": "What your name's Chaldean vibration adds to — or shifts in — the picture your birth numbers paint."},
    {"title": "Lo Shu Grid Deep Dive", "teaser": "Your present, missing and repeated numbers mapped across six planes of ability — and what the gaps reveal."},
    {"title": "Strengths & Blind Spots", "teaser": "The abilities you can count on, the edges you do not see and the one growth area that changes the most."},
    {"title": "9-Year Personal Timeline", "teaser": "Where you are in your nine-year cycle, what each coming year brings and when the next turning points arrive."},
    {"title": "12-Month Personal Guide", "teaser": "Month-by-month themes, energy shifts and focus areas for the year ahead, personalised to your numbers."},
    {"title": "Personal Growth Blueprint", "teaser": "A tailored action plan — what to lean into, what to watch for and how to work with your numbers, not against them."},
]


# ======================================================================== #
# Helpers
# ======================================================================== #

def archetype(mulank: int) -> dict:
    return ARCHETYPES[mulank]

def strength_text(number: int) -> str:
    return STRENGTHS[number]

def career_insight(mulank: int) -> str:
    return CAREER_INSIGHTS[mulank]

def namank_text(number: int) -> dict:
    return NAMANK_TRAITS[number]

def compound_meaning(compound: int):
    return COMPOUND_MEANINGS.get(compound)

def lo_shu_missing_text(digit: int) -> str:
    return LO_SHU_MISSING[digit]

def lo_shu_repeated_text(digit: int) -> str:
    return LO_SHU_REPEATED[digit]

def lo_shu_plane_text(plane: str, active: bool) -> str:
    state = "active" if active else "inactive"
    return LO_SHU_PLANES[plane][state]

def monthly_theme(number: int) -> dict:
    return MONTHLY_THEMES[number]

def year_theme(number: int) -> dict:
    return YEAR_THEMES[number]

def interplay_label(overall: str) -> dict:
    return INTERPLAY_LABELS[overall]
