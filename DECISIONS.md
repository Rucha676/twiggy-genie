# Decisions and data notes
- JSON is the canonical source; CSV is only checked for consistency. Fixtures are checksummed.
- Spice level is 0-5 in the data (dataset README says 1-5).
- Intent 6 names "Spice House 7". No such restaurant: R007 is "Dosa Junction 7"; Spice Houses are R064 and R094. Data and expectations are left unchanged. The agent must say it cannot find the name and ask, never silently substitute.
- `is_open=false` always blocks ordering. Clock-hours enforcement is opt-in (default off), pending organizer confirmation.
- Restaurant descriptions are stored as given, and will not be returned by tools or sent to the LLM.
- Profile allergens use the dataset's singular names. The API must map known plurals and reject unknown values.
