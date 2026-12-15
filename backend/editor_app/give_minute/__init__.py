"""Mode C "Give me 1 minute": 1-minute motivation videos in the Dan-Martell style, in Carina's colours.

Flow: upload the finished video + SRT → analysis (word times, face box over time, dark objects) → effect plan
(table, she accepts / swaps / deletes) → test stills → full render only after her approval.

Modules
- draw      colours, fonts, text sprites with cream glow, alpha blend, scaling from the 3840×2160 reference
- srt       SRT import, word-time estimate, optional alignment to faster-whisper word times
- analysis  face box over time (smoothed), free areas next to the head, dark objects
- effects   the effect library (TYPES + DESCRIBE), every effect = {type, t0, t1, params}
- masks     person mask: isnet-general-use AND dilated, blurred u2net_human_seg (minimum), cached per frame
- render    frame renderer (cutaway → camera → behind-person layer → foreground → timer), stills, full render
- planner   rules + Claude → plan rows; mix/tempo checks; history.json and feedback_rules.json
- sound     optional music and sounds (synthesised), second output version
- extras    thumbnail 1920×1080, titles, description, 5 hashtags, YouTube tags
- store     projects in daten/give-minute/<id>/, background jobs with progress

The approved reference renderers and example plans are in vorlagen/give-me-1-minute/.
"""
