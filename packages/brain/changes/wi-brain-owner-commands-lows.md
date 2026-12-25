section: Added

- The owner's commands, in the less usual cases (`wi-brain-owner-commands-lows`): `brain owner set` compares the card
  again before it writes and refuses when it changed meanwhile, and changes a card that holds a tab;
  `brain owner pushback on` holds `on` when the card's default cannot be read, and says so, instead of clearing the
  machine's state; a snooze says the default of the day that follows it; `brain owner propose priority.set today` is one
  question from one day to the next; `brain check` and `brain owner check` warn of a priority set in the future, and
  `brain check` of one without a valid day.
