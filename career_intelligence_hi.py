"""career_intelligence_hi.py: Hindi values for the Career Intelligence free preview (/hi/career-intelligence).

Only the preview is in Hindi. The paid report (career_intelligence_report.render_career_intelligence)
is English, and the Hindi page says so before payment.

Every text value in the teaser comes from a fixed set of constants, so exact lookups cover all of it.
An unknown value passes through unchanged.
"""
from career_growth_hi import (ABOUT_YOU_APPROACH_HI, ABOUT_YOU_ATTITUDE_HI, ABOUT_YOU_WORK_ETHIC_HI,
                              PLANET_NAME_HI, TEASER_QUOTE_HI)

ARCHETYPE_HI = {
    "The Strategic Builder": "रणनीतिक निर्माता",
    "The Independent Leader": "स्वतंत्र नेता",
    "The Visionary": "दूरदर्शी",
    "The Specialist": "विशेषज्ञ",
    "The Entrepreneurial Mind": "उद्यमी सोच वाले",
    "The Consolidator": "मज़बूती देने वाले",
    "The Reinventor": "नया रूप देने वाले",
}
ARCHETYPE_BLURB_HI = {
    "The Strategic Builder": "आप जल्दी की जीत के पीछे भागने के बजाय टिकाऊ चीज़ें खड़ी करते हैं। जहाँ काम पेचीदा हो, ज़िम्मेदारी आपकी हो और समय मिले, वहाँ आप सबसे अच्छे हैं।",
    "The Independent Leader": "आप अपनी शर्तों पर सबसे अच्छा नेतृत्व करते हैं: साफ़ अधिकार, अपना पैमाना, अपना फ़ैसला।",
    "The Visionary": "आप बाकी लोगों से आगे देखते हैं और उसी तरफ़ बढ़ते हैं। रोज़ के ढर्रे से ज़्यादा आपको नई संभावनाएँ खींचती हैं।",
    "The Specialist": "आप फैलने के बजाय गहराई में जाते हैं। जो बात सबसे ज़रूरी है, उस पर लोग आप पर भरोसा करते हैं।",
    "The Entrepreneurial Mind": "आप नतीजे की ज़िम्मेदारी ख़ुद लेने के लिए बने हैं। आज़ादी, जोखिम और कुछ नया खड़ा करना आपमें जान डालता है।",
    "The Consolidator": "जो पहले से है, उसे आप मज़बूत और टिकाऊ बनाते हैं। आपकी स्थिरता पर दूसरे आगे बढ़ते हैं।",
    "The Reinventor": "आप दोहराते नहीं, चीज़ों को नया रूप देते हैं। हर कुछ साल में आप खेल ही बदल देते हैं।",
}
DECISION_HI = {
    "The Analyst": "विश्लेषक",
    "The Fast Analyst": "तेज़ विश्लेषक",
    "The Instinctive Decision Maker": "मन की सुनकर फ़ैसला लेने वाले",
    "The Conservative Builder": "सोच-समझकर बनाने वाले",
}
PHASE_HI = {
    "Recognition & Authority": "पहचान और अधिकार",
    "Reflection & Repositioning": "सोच-विचार और नई जगह बनाना",
    "Drive & Expansion": "जोश और विस्तार",
    "Repositioning & Sharpening": "नई जगह बनाना और हुनर निखारना",
    "Growth & Expansion": "तरक्की और विस्तार",
    "Consolidation & Comfort": "मज़बूती और सुकून",
    "Consolidation & Repositioning": "मज़बूती और नई जगह बनाना",
    "Reinvention & Breakout": "नया रूप और बड़ी छलांग",
    "Detachment & Refocusing": "पुराना छोड़ना और नया ध्यान",
}
_TRAITS = {"work_ethic": ABOUT_YOU_WORK_ETHIC_HI, "approach": ABOUT_YOU_APPROACH_HI,
           "attitude": ABOUT_YOU_ATTITUDE_HI, "strength": TEASER_QUOTE_HI}


def translate_teaser(teaser: dict) -> dict:
    """A copy of the teaser with its display texts in Hindi. Keys, numbers and chart data are unchanged
    (the page turns planet and sign names into Hindi itself)."""
    if not teaser:
        return teaser
    t = dict(teaser)
    t["archetype_blurb"] = ARCHETYPE_BLURB_HI.get(t.get("archetype"), t.get("archetype_blurb"))
    for key, table in (("archetype", ARCHETYPE_HI), ("decision_style", DECISION_HI), ("phase", PHASE_HI),
                       ("quote", TEASER_QUOTE_HI), ("current_md", PLANET_NAME_HI)):
        t[key] = table.get(t.get(key), t.get(key))
    t["about_you"] = {k: _TRAITS.get(k, {}).get(v, v) for k, v in (t.get("about_you") or {}).items()}
    return t
