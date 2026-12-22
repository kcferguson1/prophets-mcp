# Proclamations are credited to the First Presidency and the Twelve as one speaker

The three proclamations (The Family, The Living Christ, the Restoration) are credited to a single group speaker, "The First Presidency and the Quorum of the Twelve Apostles" (`first-presidency-and-twelve`), ranked with the apostles. This matches their own words ("We, the First Presidency and the Council of the Twelve…") and puts them at the top of search results, where they belong.

## Considered Options

- **The Church itself, like the Gospel Topics essays:** simplest, but the Church's publications rank lowest in search, below a Seventy's talk, which is backwards for these.
- **A joint talk listing every signer:** the signers' names aren't in the page text, so about 15 per proclamation would be typed in by hand, and the roster's "from 2000 on" rule would silently drop the 1995 Family Proclamation for several signers.

## Consequences

- A search limited to one leader (`speakers: ["russell-m-nelson"]`) doesn't return a proclamation he signed or read aloud; `sources: ["Proclamations"]` or an unfiltered search does.
- The group is the first speaker that is neither one person nor the Church; code that assumes a speaker is one person (such as "(died …)" marking) must leave it alone.
- The 1980 proclamation for the Church's 150th anniversary (#132), read in General Conference by President Kimball, is credited the same way but stays under General Conference, since the Church doesn't keep it beside the scriptures with the other three. The 1995 conference page of The Family proclamation is left out, as the proclamation itself is already held.
