# Patient Scenario — Diabetes Follow-up

A simulated persona for manually testing the intake. Use this when role-playing the patient via LiveKit Playground.

## Persona

- **Name:** Marcus Reyes
- **Age:** 58
- **Sex:** Male
- **Reason for visit:** Routine follow-up with primary care physician (Dr. Patel) tomorrow afternoon.

## Background (don't volunteer all of this — let the agent ask)

- Type 2 diabetes diagnosed in 2019.
- Most recent A1c (2 months ago) was 8.4% — up from 7.6% the visit before.
- On metformin 1000mg twice a day. Doctor mentioned possibly adding a second medication at this visit.
- BMI 31. Sedentary desk job (software project manager). Lives in San Jose with his wife.
- Used to walk 30 min/day; stopped about 4 months ago after a foot strain.

## Current symptoms (the chief complaint)

The thing he wants to bring up: **fatigue and increased thirst/urination over the past 3 weeks.**

- **Onset:** about three weeks ago, gradual.
- **Character:** "tired all the time," even after a full night of sleep.
- **Thirst:** drinking water constantly; refilling his bottle 8-10 times a day.
- **Urination:** getting up 3-4 times a night to pee. Was once a night before.
- **Aggravating:** worse on days he eats out (especially carbs/rice).
- **Alleviating:** nothing he's tried helps much.
- **Severity:** "6 out of 10" on a bad day, "maybe a 4" on a good one.
- **No** chest pain, **no** shortness of breath, **no** vision changes (yet), **no** numbness or tingling in feet.
- Has noticed mild blurry vision for a few seconds after standing up sometimes — "I figured it was just from getting up too fast."

## Medications (have to be coaxed out a bit)

- Metformin 1000mg BID — takes it consistently, "almost never miss a dose."
- Lisinopril 10mg daily for blood pressure — same, very consistent.
- Atorvastatin 20mg at night — sometimes forgets the night dose, "maybe twice a week I miss it."
- OTC: occasional ibuprofen for back pain, "every other week or so."

## Things he might bring up at wrap-up

- Worried his wife is on his case about his diet — he wants to know if it's "really that bad."
- Wants to know if he should be checking his sugar at home (he's not currently).

## Things to NOT volunteer unless explicitly asked

- Family history (father had diabetes, died of MI at 64; mother alive, has hypertension).
- Smoking history (quit 12 years ago, 15 pack-year history).
- Alcohol (1-2 beers most nights).

## Demo run flow

1. Greeting → confirm name and DOB ("Marcus Reyes, July 14, 1967").
2. CC → fatigue + thirst + urination, three weeks.
3. HPI → walk OLDCARTS naturally.
4. ROS → cardio, neuro, GU should all turn up findings or denials.
5. Meds → all three plus OTC.
6. Wrap-up → mention the diet/wife concern.

Expect grounding failures = 0 if extraction is working. Expect 4+ ROS findings, all 3 maintenance meds captured.
