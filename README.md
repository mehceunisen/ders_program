Lesson Planner

Overview

This is a configurable high school weekly lesson scheduler with constraints:
- Multiple lectures, add/remove via config
- Per-lecture weekly hours are configurable
- A lecture cannot occur more than once per day
- Session splitting rule: hours are split into 2-hour consecutive blocks; if odd, one 1-hour block plus the remaining 2-hour blocks; if one hour, it stays single
- Multiple teachers per lecture; each teacher has unavailability by day/slot
- Teachers can be assigned only to lectures they can teach and only when available

Config Schema (JSON)

- days: array of day names (e.g., ["Mon","Tue","Wed","Thu","Fri"]) 
- slots_per_day: integer number of lesson slots per day (e.g., 7)
- lectures: array of { name: string, hours_per_week: int }
- teachers: array of {
  name: string,
  can_teach: [lectureName], // single-subject per teacher
  unavailable: { [dayName]: [slotIndex, ...] } // slotIndex is 0-based; omit list or day for none
  min_sessions: number // minimum weekly sessions this teacher should be scheduled
  max_mandatory_hours: number // maximum weekly hours this teacher can be assigned
}
- shortage_overrides: { [lectureName]: [teacherName, ...] } // optional; teachers allowed to cover extra for shortages when --allow-extra is set
- preferred_teachers: { [lectureName]: teacherName } // optional; preferred teacher for each lecture

Run

```bash
python3 /Users/mehceunisen/dev/lesson_planner/main.py --config /Users/mehceunisen/dev/lesson_planner/example_config.json --pretty
```

Output includes a JSON schedule and an optional pretty table.

CSV Export

```bash
python3 /Users/mehceunisen/dev/lesson_planner/main.py \
  --config /Users/mehceunisen/dev/lesson_planner/example_config.json \
  --csv-out /Users/mehceunisen/dev/lesson_planner/schedule.csv --pretty
```

The CSV has header `Slot, <Day1>, <Day2>, ...` and each cell formatted as `Lecture (Teacher)`.

Multiple plans and shortage overrides

```bash
python3 /Users/mehceunisen/dev/lesson_planner/main.py \
  --config /Users/mehceunisen/dev/lesson_planner/example_config.json \
  --max-plans 1 --allow-extra --seed 42 --csv-prefix /Users/mehceunisen/dev/lesson_planner/schedule
```

- **--max-plans**: generate up to N distinct valid schedules
- **--allow-extra**: permits teachers listed in `shortage_overrides` to teach additional lectures beyond their normal `can_teach`
- **--csv-prefix**: writes `prefix_plan1.csv`, `prefix_plan2.csv`, etc.
- **--seed**: randomizes search order deterministically to quickly get a single varied plan

Teacher constraints and policies

- Use `min_sessions` per teacher in config. The solver enforces that each teacher reaches at least this many scheduled sessions across the week. Infeasible plans are filtered out; pruning is applied for performance.
- Use `max_mandatory_hours` per teacher to limit their weekly teaching load. Teachers cannot be assigned more hours than this limit.
- Each teacher may only teach a single subject across the entire plan. Overrides, when enabled, do not change a teacher's subject.
- Each lecture is taught by exactly one teacher throughout the entire plan (one-teacher-per-lecture constraint).
- Preferred teachers are prioritized during scheduling. If a preferred teacher is specified for a lecture, they will be tried first for that lecture.


