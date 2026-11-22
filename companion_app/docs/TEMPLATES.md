# World Anvil article templates — field reference

Captured from the World Anvil article editor, World Anvil 0.9.15.050, 11 September 2026.

Every field the editor exposes, in editor order, for every article type. `Key` is the
internal field name, useful for scripting later. `Input` says what kind of control the
field is: `textarea` fields take BBCode prose, `input` fields take a short value,
`search → X` fields link to another article of type X and are filled by searching, and
`(multi)` marks a link field that accepts several entries. `Notes` carries the editor's
own prompt text where World Anvil supplies one.

A label is written here with a capital first letter even where the editor shows it
in lower case: World Anvil's Conflict template had `engagement` and `result`
beside `Prelude` and `Legacy`, and the app reads these labels as its headings.

## Article types and the templates behind them

The editor offers 29 article types built on 25 underlying templates. Country, Military and
Religion are the Organization template with a variant preset; God/Deity is the Character
(Person) template with a variant. A variant changes which fields the editor emphasises,
not which fields exist — every field listed for Organization is present on a Religion
article, and the Divine/Deity group is present on every Character article.

| Article type | Template | Variant |
|---|---|---|
| Generic | Generic | — |
| Building | Landmark | — |
| Character | Person | — |
| Country | Organization | country |
| Military | Organization | military |
| God/Deity | Person | deity |
| Geography | Location | — |
| Item | Item | — |
| Organization | Organization | — |
| Religion | Organization | religion |
| Species | Species | — |
| Vehicle | Vehicle | — |
| Settlement | Settlement | — |
| Condition | Condition | — |
| Conflict | MilitaryConflict | — |
| Document | Document | — |
| Culture / Ethnicity | Ethnicity | — |
| Language | Language | — |
| Material | Material | — |
| Military Formation | Formation | — |
| Myth | Myth | — |
| Natural Law | Law | — |
| Plot | Plot | — |
| Profession | Profession | — |
| Prose | Prose | — |
| Title | Rank | — |
| Spell | Spell | — |
| Technology | Technology | — |
| Tradition | Ritual | — |

Session Report articles use the Report template, listed at the end; they are created from
the campaign side and do not appear in the article-type picker.

## Sections common to every template

Six sections wrap each template, and they hold the same fields everywhere:

- **Header** — Icon, Title, Pronunciation, Subheading, Credits, Storyteller Seeds.
- **Footer** — Full Width Footer, Author's Notes, Type (links to a Block).
- **Sidebar Top** — Portrait Image where the template has one, then Sidebar Top.
- **Sidebar Panel** — opens with Sidebar Panel Top and closes with Sidebar Panel Bottom,
  with the template's short metadata fields between them.
- **Sidebar Bottom** — Sidebar Bottom.

Footnotes sits at the end of the Body on every template except Military Formation, where
it sits in the Footer.

## Reconciliation with the notes already in CLAUDE.md

Points where the editor disagrees with what the corpus records:

- **Organization has no Wildlife field.** The nations' field list in CLAUDE.md included
  one. Wildlife is written inside Territory. The template's labels are those in the
  Organization table below: Organization structure, Demography & Population, Territory,
  Technological and Scientific Level, Political Intrigue & Influence and so on. Older
  notes gave Structure, Demography and Population, Territories and Technological Level.
- **The label mismatch flagged for Religion does not exist.** Religion is the Organization
  template unchanged, so a nation and a faith carry the same labels. The variant adds
  nothing and removes nothing.
- **Settlement's geography field is labelled "Settlement" in the editor**, not "Geography",
  though its prompt text asks for the location's geographic features. Its key is
  `geography`.
- **Tradition's participants field is labelled "Participants"**, not "Participants & Key
  Roles", and the template has no Storyteller Notes field — the header's Storyteller Seeds
  is the author-only field.
- **Character label drift**: the editor reads Contacts & Relations, Religious Views,
  Hobbies & Pets, Personality Quirks, Virtues & Personality perks, Vices & Personality
  flaws, Skin Tone/Pigmentation, Quotes & Catchphrases, Aligned Organization, Other
  Affiliations, Known Languages. Two World Anvil typos are reproduced as they appear:
  "Failures & Embarassments" and "Past Rabks".
- **Species label drift**: Genetics and Reproduction, Ecology and Habitats, Dietary Needs
  and Habits, Behaviour, Uses, Products & Exploitation, Symbiotic and Parasitic organisms,
  Culture and Cultural Heritage, Common Customs, Traditions, and Rituals.
---

## Generic — Generic

### Header

| Field | Key | Input |
|---|---|---|
| Icon | `icon` | iconPicker |
| Title | `title` | inputHeader |
| Pronunciation | `pronunciation` | inputSideheader |
| Subheading | `subheading` | inputSubheader |
| Credits | `credits` | textarea |
| Storyteller Seeds | `seeded` | textarea |

### Body

| Field | Key | Input |
|---|---|---|
| Article Content | `content` | textarea |
| Footnotes | `footnotes` | textarea |

### Footer

| Field | Key | Input |
|---|---|---|
| Full Width Footer | `fullfooter` | textarea |
| Author's Notes | `authornotes` | textarea |
| Type | `block` | search → Block |

### Sidebar

| Field | Key | Input |
|---|---|---|
| Sidebar Top | `sidebarcontent` | textarea |
| Sidebar Panel Top | `sidepanelcontenttop` | textarea |
| Sidebar Panel Bottom | `sidepanelcontent` | textarea |
| Sidebar Bottom | `sidebarcontentbottom` | textarea |

---

## Person — Character, God/Deity

### Header

Icon, Title, Pronunciation, Subheading, Credits, Storyteller Seeds, then:

**Naming** — group

| Field | Key | Input |
|---|---|---|
| Honorific / Title | `honorific` | widget |
| Given Name | `firstname` | widget |
| Middle Name | `middlename` | widget |
| Family Name | `lastname` | widget |
| Maiden Name | `maidenname` | widget |
| Suffix | `suffix` | widget |
| Nickname / Alias | `nickname` | widget |

### Body

Article Content (`content`), then five groups, then Footnotes (`footnotes`).

**Divine/Deity** — group

| Field | Key | Input |
|---|---|---|
| Divine Domains | `domains` | textarea |
| Artifacts | `artifacts` | textarea |
| Holy Books & Codes | `codes` | textarea |
| Divine Symbols & Sigils | `holysymbols` | textarea |
| Tenets of Faith | `tenets` | textarea |
| Holidays | `holidays` | textarea |
| Divine Goals | `goals` | textarea |

**Physical Description** — group

| Field | Key | Input |
|---|---|---|
| General Physical Condition | `physique` | textarea |
| Body Features | `bodyFeatures` | textarea |
| Facial Features | `facialFeatures` | textarea |
| Identifying features | `identifyingCharacteristics` | textarea |
| Physical Quirks | `quirksPhysical` | textarea |
| Special Abilities | `specialAbilities` | textarea |
| Apparel & Accessories | `clothing` | textarea |
| Specialized Equipment | `items` | textarea |

**Mental characteristics** — group

| Field | Key | Input |
|---|---|---|
| Personal History | `history` | textarea |
| Gender Identity | `genderidentity` | textarea |
| Sexuality | `sexuality` | textarea |
| Education | `education` | textarea |
| Employment | `employment` | textarea |
| Accomplishments & Achievements | `achievements` | textarea |
| Failures & Embarrassments | `failures` | textarea |
| Mental Trauma | `mentalTraumas` | textarea |
| Intellectual Characteristics | `intellectualCharacteristics` | textarea |
| Morality & Philosophy | `morality` | textarea |
| Taboos | `taboos` | textarea |

**Personality Characteristics** — group

| Field | Key | Input |
|---|---|---|
| Motivation | `motivation` | textarea |
| Savvies & Ineptitudes | `savviesIneptitudes` | textarea |
| Likes & Dislikes | `likesDislikes` | textarea |
| Virtues & Perks | `virtues` | textarea |
| Vices & flaws | `vices` | textarea |
| Tics & Quirks | `quirksPersonality` | textarea |
| Hygiene | `hygiene` | textarea |
| Representation & Legacy | `representationLegacy` | textarea |

**Social** — group

| Field | Key | Input |
|---|---|---|
| Reign | `reign` | textarea |
| Contacts, Relations & Other Affiliations | `relations` | textarea |
| Family Ties | `family` | textarea |
| Religious Views | `religion` | textarea |
| Social Aptitude | `socialAptitude` | textarea |
| Mannerisms | `mannerisms` | textarea |
| Pets & Hobbies | `hobbies` | textarea |
| Speech | `speech` | textarea |
| Wealth | `wealth` | textarea |

### Footer

Full Width Footer, Author's Notes, Type (`block`, search → Block).

### Sidebar Top

| Field | Key | Input |
|---|---|---|
| Portrait Image | `portrait` | image |
| Sidebar Top | `sidebarcontent` | textarea |

### Sidebar Panel

| Field | Key | Input |
|---|---|---|
| Sidebar Panel Top | `sidepanelcontenttop` | textarea |
| Classification | `classification` | input |
| Religions | `religions` | search → Organization (multi) | not on the editor page, never returned by the API |
| Alignment (Roleplaying) | `rpgAlignment` | input |
| Current Status | `currentstatus` | input |
| Current Location | `currentLocation` | search → Location |
| Current Vehicle (Currently on Board) | `vehicle` | search → Vehicle |
| Species | `species` | search → Species |
| Held Items | `heldItems` | search → Item | not on the editor page, never returned by the API |
| Conditions | `conditions` | search → Condition (multi) |
| Ethnicity | `ethnicity` | search → Ethnicity |
| Secondary Ethnicities/Cultures | `otherethnicities` | search → Ethnicity (multi) |
| Realm | `realm` | search → Location |
| Church/Cult | `church` | search → Organization |
| Currently Held Titles | `currentRanks` | search → Rank (multi) | not on the editor page, never returned by the API |
| Titles | `titles` | textarea |
| Professions | `professions` | search → Profession (multi) | not on the editor page, never returned by the API |
| Past Rabks | `pastRanks` | search → Rank (multi) | not on the editor page, never returned by the API |
| Age | `age` | textarea |
| Birthday Date | `dobDisplay` | input |
| Year of Birth | `dob` | number |
| Death Date | `dodDisplay` | input |
| Year of Death | `dod` | number |
| Circumstances of Birth | `circumstancesBirth` | input |
| Circumstances of Death | `circumstancesDeath` | input |
| Place of birth | `birthplace` | input |
| Place of Death | `deathplace` | input |
| Family | `familyorganization` | search → Organization |
| Current Residence | `residence` | input |
| Pronouns | `pronouns` | input |
| Sex | `sex` | input |
| Gender | `gender` | input |
| Presentation | `presentation` | input |
| Eyes | `eyes` | input |
| Hair | `hair` | input |
| Skin/Feathers/Fur Pigmentation | `skin` | input |
| Height | `height` | input |
| Weight | `weight` | input |
| Famous Quotes & Catchphrases | `quotes` | textarea |
| Owned Vehicles | `vehicles` | search → Vehicle (multi) | not on the editor page, never returned by the API |
| Religious Belief/Deity | `deity` | input |
| Affiliated Organization, Primary | `organization` | search → Organization |
| Affiliated Organizations, Extended | `relatedorganizations` | search → Organization (multi) |
| Related Myths | `myths` | search → Myth (multi) | not on the editor page, never returned by the API |
| Plots | `plots` | search → Plot (multi) | not on the editor page, never returned by the API |
| Related Reports | `relatedReports` | search → Report (multi) | not on the editor page, never returned by the API |
| Known Languages | `languages` | textarea |
| Founded Locations | `foundedLocations` | search → Location (multi) |
| Primary Ruled Locations | `locations` | search → Location (multi) |
| Ruled Locations | `ruledLocations` | search → Location (multi) |
| Related Prose Articles (Seen at...) | `proses` | search → Prose (multi) |
| Character Prototype | `characterPrototype` | textarea |
| Sidebar Panel Bottom | `sidepanelcontent` | textarea |

### Sidebar Bottom

Sidebar Bottom (`sidebarcontentbottom`).

Age is computed from Year of Birth and Year of Death against the world's current date, so
filling Age directly overrides that calculation.

---

## Organization — Country, Military, Organization, Religion

### Header

Icon, Title, Pronunciation, Subheading, Credits, Storyteller Seeds.

### Body

| Field | Key | Input |
|---|---|---|
| Article Content | `content` | textarea |
| Organization structure | `structure` | textarea |
| Culture | `culture` | textarea |
| Public Agenda | `publicAgenda` | textarea |
| Assets | `assets` | textarea |
| History | `history` | textarea |
| Disbandment | `disbandment` | textarea |
| Demography & Population | `demographics` | textarea |
| Territory | `territory` | textarea |
| Military | `military` | textarea |
| Technological and Scientific Level | `technology` | textarea |
| Religion | `religion` | textarea |
| Foreign Relations | `foreignrelations` | textarea |
| Laws | `laws` | textarea |
| Agriculture & Industry | `agricultureAndIndustry` | textarea |
| Trade & Transport | `tradeAndTransport` | textarea |
| Education | `education` | textarea |
| Infrastructure | `infrastructure` | textarea |
| Mythology | `mythos` | textarea |
| Divine Origins | `origins` | textarea |
| Cosmological Views | `cosmology` | textarea |
| Tenets of Faith | `tenets` | textarea |
| Ethics | `ethics` | textarea |
| Worship | `worship` | textarea |
| Priesthood | `priesthood` | textarea |
| Granted Divine Powers | `divinepowers` | textarea |
| Political Intrigue & Influence | `intrigue` | textarea |
| Sects | `sects` | textarea |
| Footnotes | `footnotes` | textarea |

### Footer

Full Width Footer, Author's Notes, Type (`block`, search → Block).

### Sidebar Top

| Field | Key | Input |
|---|---|---|
| Flag / Banner Image | `flag` | image |
| Motto / Slogan / Axiom | `motto` | input |
| Sidebar Top | `sidebarcontent` | textarea |

### Sidebar Panel

| Field | Key | Input |
|---|---|---|
| Sidebar Panel Top | `sidepanelcontenttop` | textarea |
| Founding Date | `foundingDate` | input |
| Dissolution Date | `dissolutionDate` | input |
| Type | `type` | typeSearch |
| Capital | `capital` | search → Location |
| Alternative Names | `alternativeNames` | input |
| Predecessor Organizations | `predecessors` | search → Organization (multi) |
| Successor Organizations | `successors` | search → Organization (multi) |
| Formation Type | `formation` | search → Formation |
| Training Level | `trainingLevel` | choicesList |
| Veterancy Level | `veterancy` | choicesList |
| Demonym | `demonym` | input |
| Leader | `leader` | search → Person |
| Ruling Organization | `rulingorganization` | search → Organization |
| Leader Title | `leadertitle` | search → Rank |
| Family Leader | `familyleader` | search → Person |
| Founders | `founders` | search → Person (multi) |
| Head of State | `headofstate` | search → Person |
| Head of Government | `headofgovernment` | search → Person |
| Government System | `governmentsystem` | choicesList |
| Power structure system | `powerstructure` | choicesList |
| Economic System | `economicsystem` | choicesList |
| Gazetteer | `gazetteer` | textarea |
| Official Currency | `currency` | textarea |
| Exports | `exports` | textarea |
| Imports | `imports` | textarea |
| Legislative Body | `legislative` | textarea |
| Judicial Body | `judicial` | textarea |
| Executive Body | `executive` | textarea |
| Official State Religion | `statereligion` | search → Organization |
| Parent Organization | `parent` | search → Organization |
| Subsidiary Organizations | `children` | search → Organization (multi) | not on the editor page, never returned by the API |
| Deities | `deities` | search → Person (multi) |
| Geographic Location / Base Settlement / HQ | `geographicLocation` | search → Location |
| Recognised/Official Languages | `languages` | search → Language (multi) |
| Related Traditions | `traditions` | search → Ritual (multi) |
| Related Ranks & Titles | `organizationranks` | search → Rank (multi) | not on the editor page, never returned by the API |
| Related Professions | `professions` | search → Profession (multi) | not on the editor page, never returned by the API |
| Controlled Locations | `locations` | search → Location (multi) |
| Contested Locations | `contestedlocations` | search → Location (multi) | not on the editor page, never returned by the API |
| Neighboring Geopolitical Organizations | `neighbors` | search → Organization (multi) |
| Manufactured Items | `manufactureditems` | search → Item (multi) | not on the editor page, never returned by the API |
| Related Items | `items` | search → Item (multi) | not on the editor page, never returned by the API |
| Organization Vehicles | `vehicles` | search → Vehicle (multi) | not on the editor page, never returned by the API |
| Divines | `divines` | search → Person (multi) | not on the editor page, never returned by the API |
| Notable Members | `people` | search → Person (multi) |
| Related Species | `relatedSpecies` | search → Species (multi) |
| Related Ethnicities | `ethnicities` | search → Ethnicity (multi) |
| Related Myths | `myths` | search → Myth (multi) | not on the editor page, never returned by the API |
| Related Plots | `plots` | search → Plot (multi) | not on the editor page, never returned by the API |
| Historical Entries | `historicalEntries` | — | not on the editor page, never returned by the API |
| Sidebar Panel Bottom | `sidepanelcontent` | textarea |

### Sidebar Bottom

Sidebar Bottom (`sidebarcontentbottom`).

Dissolution Date marks an organization dissolved, so it stays empty for a living one.
---

## Settlement — Settlement

Header and Footer as common. Body:

| Field | Key | Editor prompt |
|---|---|---|
| Article Content | `content` |  |
| Demographics | `demographics` | How is the population distributed amongst species, ethnicities, wealth classes and professions? |
| Government | `government` | How is the settlement run? Laws, taxation, and who keeps it alive. |
| Defences | `defences` | Palisades, walls, moats, towers, raised bridges. |
| Industry and Trade | `industry` | What its inhabitants do for a living; imports, exports, manufacturing. |
| Infrastructure | `infrastructure` | Transport and power supplies: watermills, sewers, roads, bridges, shipyards. |
| Districts | `district` | Formal and informal sub-divisions of power. |
| Assets | `assets` | Equipment, stores, valuables. |
| Guilds and Factions | `guilds` | Factions affecting politics and finance. |
| History | `history` | The most important historical events here. |
| Points of Interest | `pointOfInterest` | Unique geography, impressive buildings, trading markets. |
| Tourism | `tourism` | What visitors come to see; where they stay. |
| Architecture | `architecture` | Style, materials, ornament; whether it matches the city. |
| Geography | `geography` | Terrain, fresh water, coast, scenery. Labelled "Settlement" in the editor. |
| Climate | `climate` | Long-term weather and temperature; wind; precipitation. |
| Natural Resources | `naturalresources` | What can be extracted here. |
| Footnotes | `footnotes` |  |

### Sidebar Top

Portrait Image (`portrait`), Sidebar Top (`sidebarcontent`).

### Sidebar Panel

| Field | Key | Input |
|---|---|---|
| Sidebar Panel Top | `sidepanelcontenttop` | textarea |
| Date that Became a ruin if any | `ruined` | input |
| Founding Date | `constructed` | input |
| Founders | `founders` | search → Person (multi) |
| Alternative Name(s) | `alternativename` | input |
| Type | `type` | search → LocationType |
| Population | `population` | input |
| Inhabitants Demonym | `demonym` | input |
| Related Ethnicities | `ethnicities` | search → Ethnicity (multi) |
| Parent Location | `parent` | search → Location |
| Included Locations | `children` | search → Location (multi) | not on the editor page, never returned by the API |
| Ruler / Owner | `person` | search → Person |
| Additional Rulers/Owners | `additionalRulers` | search → Person (multi) |
| Owning Rank | `rank` | search → Rank |
| Owning Organization | `organization` | search → Organization |
| Characters in Location | `people` | search → Person (multi) | not on the editor page, never returned by the API |
| Vehicles Present | `vehiclesPresent` | search → Vehicle (multi) | not on the editor page, never returned by the API |
| Rituals | `rituals` | search → Ritual (multi) | not on the editor page, never returned by the API |
| Important Traditions | `importantTraditions` | search → Ritual (multi) | not on the editor page, never returned by the API |
| Professions | `professions` | search → Profession (multi) | not on the editor page, never returned by the API |
| Related Report (Primary Locations) | `reportprimarylocations` | search → Report (multi) | not on the editor page, never returned by the API |
| Related Report (Secondary Locations) | `reportsecondarylocations` | search → Report (multi) | not on the editor page, never returned by the API |
| Materials | `materials` | search → Material (multi) | not on the editor page, never returned by the API |
| Plots | `plots` | search → Plot (multi) | not on the editor page, never returned by the API |
| Sidebar Panel Bottom | `sidepanelcontent` | textarea |

Anything entered at all in Ruined Settlement marks the settlement as ruined.

---

## Location — Geography

Header, Footer and Sidebar Top as common (with Portrait Image). Body:

| Field | Key | Editor prompt |
|---|---|---|
| Article Content | `content` |  |
| Geography | `geography` | Terrain, fresh water, coast, scenery. |
| Ecosystem | `ecosystem` | How creatures and plants interact; symbiotic or parasitic relationships. |
| Ecosystem Cycles | `ecosystemCycles` | How the ecosystem changes over the year. |
| Localized Phenomena | `localizedPhenomena` | Natural or supernatural phenomena unique to this place. |
| Climate | `climate` | Long-term weather and temperature. |
| Flora & Fauna | `florafauna` | Summary of the animals and plants that live here. |
| Natural Resources | `naturalresources` | What can be extracted here. |
| History | `history` | The most important historical events here. |
| Tourism | `tourism` | What visitors come to see. |
| Footnotes | `footnotes` |  |

### Sidebar Panel

| Field | Key | Input |
|---|---|---|
| Sidebar Panel Top | `sidepanelcontenttop` | textarea |
| Alternative Name(s) | `alternativename` | input |
| Type | `type` | search → LocationType |
| Vehicles Present | `vehiclesPresent` | search → Vehicle (multi) | not on the editor page, never returned by the API |
| Location Under | `parent` | search → Location |
| Included Locations | `children` | search → Location (multi) |
| Included Organizations | `includedOrganizations` | search → Organization (multi) |
| Ruler / Owner | `person` | search → Person |
| Additional Rulers/Owners | `additionalRulers` | search → Person (multi) |
| Owning Rank | `rank` | search → Rank |
| Owning Organization | `organization` | search → Organization |
| Related Ethnicities | `ethnicities` | search → Ethnicity (multi) |
| Organizations Contesting Ownership of the Location | `contenders` | search → Organization (multi) |
| Characters in Location | `people` | search → Person (multi) | not on the editor page, never returned by the API |
| Rituals | `rituals` | search → Ritual (multi) | not on the editor page, never returned by the API |
| Important Traditions | `importantTraditions` | search → Ritual (multi) | not on the editor page, never returned by the API |
| Related Report (Primary Locations) | `reportprimarylocations` | search → Report (multi) | not on the editor page, never returned by the API |
| Related Report (Secondary Locations) | `reportsecondarylocations` | search → Report (multi) | not on the editor page, never returned by the API |
| Species | `species` | search → Species (multi) | not on the editor page, never returned by the API |
| Myths | `myths` | search → Myth (multi) | not on the editor page, never returned by the API |
| Plots | `plots` | search → Plot (multi) | not on the editor page, never returned by the API |
| Professions | `professions` | search → Profession (multi) | not on the editor page, never returned by the API |
| Materials | `materials` | search → Material (multi) | not on the editor page, never returned by the API |
| Related Histories | `relatedHistories` | — | not on the editor page, never returned by the API |
| Sidebar Panel Bottom | `sidepanelcontent` | textarea |

---

## Landmark — Building

Header, Footer and Sidebar Top as common (with Portrait Image). Body:

| Field | Key | Editor prompt |
|---|---|---|
| Article Content | `content` |  |
| Purpose | `purpose` | What the building is for; whether that has changed over time. |
| Design | `design` | Shape, size, colours, materials. |
| Entries | `entries` | How you get in and out; restrictions, locks. |
| Sensory & Appearances | `sensory` | Temperature, light, smell, common sounds. |
| Denizens | `denizens` | Who lives or is regularly found here. |
| Contents & Furnishings | `contents` | Tools, furniture, devices inside. |
| Valuables & Treasure | `valuables` | Treasures to be found, judged by who lives there. |
| Hazards & Traps | `hazards` | Traps and dangers; how they are activated. |
| Special Properties | `properties` | Special equipment or properties the space needs. |
| Alterations | `alterations` | How the building has changed over time, and why. |
| Architecture | `architecture` | Style, materials, ornament. |
| Defenses | `defences` | Walls, moats, towers. |
| History | `history` | The most important historical events here. |
| Tourism | `tourism` | What visitors come to see. |
| Footnotes | `footnotes` |  |

### Sidebar Panel

| Field | Key | Input |
|---|---|---|
| Sidebar Panel Top | `sidepanelcontenttop` | textarea |
| Date that became a ruin | `ruined` | input |
| Construction Date | `constructed` | input |
| Alternative Name(s) | `alternativename` | input |
| Type | `type` | search → LocationType |
| Parent Location | `parent` | search → Location |
| Included Locations | `children` | search → Location (multi) | not on the editor page, never returned by the API |
| Environmental Effects | `effects` | textarea |
| Connected Rooms | `connectedRooms` | search → Location (multi) |
| Professions | `professions` | search → Profession (multi) | not on the editor page, never returned by the API |
| Ruler / Owner | `person` | search → Person |
| Additional Rulers/Owners | `additionalRulers` | search → Person (multi) |
| Related Ethnicities | `ethnicities` | search → Ethnicity | not on the editor page, never returned by the API |
| Owning Rank | `rank` | search → Rank |
| Including Vehicle | `vehicle` | search → Vehicle |
| Vehicles Present | `vehiclesPresent` | search → Vehicle (multi) |
| Owning Organization | `organization` | search → Organization |
| Organizations Contesting Ownership of the Landmark | `contenders` | search → Organization (multi) |
| Characters in Location | `people` | search → Person (multi) | not on the editor page, never returned by the API |
| Related Tradition (Primary) | `rituals` | search → Ritual (multi) | not on the editor page, never returned by the API |
| Related Traditions | `importantTraditions` | search → Ritual (multi) | not on the editor page, never returned by the API |
| Related Report (Primary Locations) | `reportprimarylocations` | search → Report (multi) | not on the editor page, never returned by the API |
| Related Report (Secondary Locations) | `reportsecondarylocations` | search → Report (multi) | not on the editor page, never returned by the API |
| Materials | `materials` | search → Material (multi) | not on the editor page, never returned by the API |
| Related Plots | `plots` | search → Plot (multi) | not on the editor page, never returned by the API |
| Sidebar Panel Bottom | `sidepanelcontent` | textarea |

Anything entered in Ruined Structure marks the building as a ruin.

---

## Species — Species

Header, Footer and Sidebar Top as common (with Portrait Image, plus an "Is it Extinct?"
switch, `isExtinct`). Body: Article Content, three groups, then Footnotes.

**Basic Information** — group

| Field | Key |
|---|---|
| Anatomy & Morphology | `anatomy` |
| Biological Traits | `traits` |
| Genetics & Reproduction | `genetics` |
| Growth Rate & Stages | `growthrate` |
| Ecology & Habitat | `ecology` |
| Dietary needs & habits | `diet` |
| Biological Cycle | `biocycle` |
| Behaviour & Psychology | `behaviour` |

**Additional Information** — group

| Field | Key |
|---|---|
| Social Structure | `socialstructure` |
| Domestication | `domestication` |
| Uses, Byproducts & Exploitation | `uses` |
| Facial Characteristics and Features | `facialCharacteristics` |
| Geographic Origin and Distribution | `geographicalOrigin` |
| Average Intelligence | `averageIntelligence` |
| Perception & Sensory / Extrasensory capabilities | `perception` |
| Symbiotic and Parasitic species | `symbiotic` |

**Civilization and Culture** — group

| Field | Key |
|---|---|
| Naming Traditions | `namingTraditions` |
| Major Organizations | `majorOrganizations` |
| Beauty Ideals | `beautyIdeals` |
| Gender Ideals | `genderIdeals` |
| Courtship Ideals | `courtshipIdeals` |
| Relationship Ideals | `relationshipsIdeals` |
| Attained technological level | `technologicalLevel` |
| Major Language Groups and Dialects | `languages` |
| Common etiquette | `etiquette` |
| Dress code | `dresscode` |
| Culture and Cultural Heritage | `culture` |
| Common customs and observed traditions | `customs` |
| Taboos | `taboos` |
| History | `history` |
| Major historical figures | `historicalFigures` |
| Myths and legends | `mythsAndLegends` |
| Interspecies relations | `interspeciesRelations` |

### Sidebar Panel

| Field | Key | Input |
|---|---|---|
| Is it Extinct? | `isExtinct` | switch |
| Sidebar Panel Top | `sidepanelcontenttop` | textarea |
| Parent species | `parents` | search → Species (multi) |
| Genetic Descendants | `children` | search → Species (multi) |
| Scientific Classification | `trinominal` | input |
| Origin/Ancestry | `ancenstry` | input |
| Average Lifespan | `lifespan` | input |
| Conservation Status | `conservation` | input |
| Average Height | `averageHeight` | textarea |
| Average Weight | `averageWeight` | textarea |
| Average Length | `averageLength` | textarea |
| Average Physique | `averagePhysique` | textarea |
| Body Tint, Colouring and Marking | `skinHairColor` | textarea |
| Geographic Distribution | `locations` | search → Location (multi) |
| Related Organizations | `relatedOrganizations` | search → Organization (multi) |
| Related Ethnicities | `ethnicities` | search → Ethnicity (multi) |
| Related Myths | `myths` | search → Myth (multi) | not on the editor page, never returned by the API |
| Discovered by | `discoverer` | search → Person |
| Related Technologies | `relatedTechnologies` | search → Technology (multi) | not on the editor page, never returned by the API |
| Related Materials | `materials` | search → Material (multi) | not on the editor page, never returned by the API |
| Sidebar Panel Bottom | `sidepanelcontent` | textarea |
---

## Ethnicity — Culture / Ethnicity

Header, Footer and Sidebar Top as common (with Portrait Image). Body: Article Content,
three groups, Major Organizations (`majorOrganizations`), then Footnotes.

**Naming Traditions** — group

| Field | Key | Editor prompt |
|---|---|---|
| Feminine Names | `femalenames` | Names usually given to women; patterns and meanings. |
| Masculine Names | `malenames` | Names usually given to men. |
| Unisex Names | `unisexnames` | Gender-neutral names, and who receives them. |
| Family Names | `familynames` | Inheritance of family names; prestige. |
| Other Names | `othernames` | Any other type of name in this culture. |

**Culture** — group

| Field | Key | Editor prompt |
|---|---|---|
| Major language groups & dialects | `languages` | Languages traditionally spoken, and regional variation. |
| Culture & cultural heritage | `culture` | What current generations inherited, tangible and intangible. |
| Customary codes & shared values | `sharedValues` | Moral values and beliefs. |
| Attained Technological Levels | `technologicalLevel` | How widely available technology is; secret technology. |
| Common etiquette | `etiquette` | Greetings, apologies, respect for elders. |
| Dress code | `dresscode` | How people dress, and how it changes by situation and age. |
| Art & Architecture | `art` | Building styles, artistic influences and recurring themes. |
| Foods & Cuisine | `foodsAndCuisine` | Ingredients and cooking methods available to the culture. |
| Common customs & observed traditions | `customs` | Holidays, festivals, superstitions, common beliefs. |
| Birth & Baptismal Rites | `birthrights` | Traditions around birth and the first days of life. |
| Coming of Age Rites | `comingofagerights` | Transition from childhood to adulthood; legal status. |
| Funerary & memorial customs | `funeraryCustoms` | Death traditions, afterlife beliefs, grieving period. |
| Taboos | `taboos` | What is forbidden or frowned upon, and its legal status. |
| Myths & legends | `mythsAndLegends` | Foundational myths and other stories. |
| Major historical figures | `historicalFigures` | Members still remembered, and why. |

**Ideals** — group

| Field | Key | Editor prompt |
|---|---|---|
| Beauty Ideals | `beautyIdeals` | What this culture considers beautiful; treatment of those who don't fit. |
| Gender Ideals | `genderIdeals` | How gender works; traits and roles assigned. |
| Courtship Ideals | `courtshipIdeals` | The traditional way to start a romantic relationship. |
| Relationship Ideals | `relationshipsIdeals` | The relationship model and its role in the culture. |

### Sidebar Panel

| Field | Key | Input |
|---|---|---|
| Sidebar Panel Top | `sidepanelcontenttop` | textarea |
| Parent ethnicities | `parents` | search → Ethnicity (multi) |
| Diverged ethnicities | `children` | search → Ethnicity (multi) | not on the editor page, never returned by the API |
| Encompassed species | `species` | search → Species (multi) | not on the editor page, never returned by the API |
| Related Organizations | `organizations` | search → Organization (multi) | not on the editor page, filled in from other articles |
| Related Items | `items` | search → Item (multi) | not on the editor page, never returned by the API |
| Related Myths | `myths` | search → Myth (multi) | not on the editor page, never returned by the API |
| Languages spoken | `relatedlanguages` | search → Language (multi) | not on the editor page, never returned by the API |
| Related Locations | `locations` | search → Location (multi) |
| Members | `people` | search → Person (multi) | not on the editor page, filled in from other articles |
| Members by another ethnicity | `persons` | search → Person (multi) | not on the editor page, filled in from other articles |
| Sidebar Panel Bottom | `sidepanelcontent` | textarea |

The editor shows two of these: Parent ethnicities and Related Locations. World
Anvil fills the three marked as filled in from other articles itself, and the
labels on Members and Members by another ethnicity are this reference's, since
the editor gives them none: Related Organizations from each organization's
Related Ethnicities, Members from each person's Ethnicity, and Members by
another ethnicity from each person's Other Ethnicities/Cultures.

---

## Ritual — Tradition

### Body

| Field | Key |
|---|---|
| Article Content | `content` |
| History | `history` |
| Execution | `execution` |
| Components and Tools | `components` |
| Participants & Key Roles | `participants` |
| Observance | `observance` |
| Footnotes | `footnotes` |

### Sidebar Panel

| Field | Key | Input |
|---|---|---|
| Sidebar Panel Top | `sidepanelcontenttop` | textarea |
| Primary Related Location | `location` | search → Location |
| Important Locations | `importantLocations` | search → Location (multi) |
| Related Organizations | `organizations` | search → Organization (multi) |
| Related Ethnicities | `ethnicities` | search → Ethnicity (multi) |
| Sidebar Panel Bottom | `sidepanelcontent` | textarea |

No Portrait Image on this template.

---

## Item — Item

### Body

| Field | Key | Editor prompt |
|---|---|---|
| Article Content | `content` |  |
| Mechanics & Inner Workings | `mechanics` | What the item does and how; internal components. |
| Manufacturing Process | `manufacturingProcess` | The process followed to create it. |
| History | `history` | Who made it, and previous owners. |
| Significance | `significance` | Importance to owners or the world; what it symbolizes. |
| Footnotes | `footnotes` |  |

### Sidebar Panel

| Field | Key | Input |
|---|---|---|
| Sidebar Panel Top | `sidepanelcontenttop` | textarea |
| Type | `type` | typeSearch |
| Creation Date | `itemCreationDate` | input |
| Destruction Date | `itemDestructionDate` | input |
| Current Geographic Location | `currentLocation` | search → Location |
| Current Holder (Character) | `currentHolder` | search → Person |
| Modeled After / Subtype Of | `parent` | search → Item |
| Used By | `children` | search → Item (multi) | not on the editor page, never returned by the API |
| Manufacturer | `manufacturer` | search → Organization |
| Creator | `creator` | search → Person |
| Related Technologies | `technologies` | search → Technology (multi) |
| Related Ethnicities | `ethnicities` | search → Ethnicity (multi) |
| Owning Organization | `organization` | search → Organization |
| Related Condition | `condition` | search → Condition |
| Rarity | `rarity` | textarea |
| Weight | `weight` | input |
| Dimensions | `dimensions` | input |
| Base Price | `price` | input |
| Materials & Components | `rawMaterials` | textarea |
| Tooling | `tooling` | textarea |
| Related Myths | `myths` | textarea | not on the editor page, never returned by the API |
| Related Materials | `materials` | textarea | not on the editor page, never returned by the API |
| Sidebar Panel Bottom | `sidepanelcontent` | textarea |
| Credits | `credits` | textarea |

---

## Material — Material

Body: Article Content, three groups, then Footnotes.

**Properties** — group

| Field | Key |
|---|---|
| Physical Characteristics | `characteristics` |
| Properties | `properties` |
| Compounds | `compounds` |
| Geology & Geography | `geo` |
| Origin | `origin` |
| Half life / Deterioration / Expiration | `halflife` |

**History & Usage** — group

| Field | Key |
|---|---|
| History | `history` |
| Discovery | `discovery` |
| Common use | `useCommon` |
| Cultural Significance and Usage | `useCultural` |
| Industrial Use | `useIndustrial` |
| Refinement | `refinement` |
| Manufacturing & Products | `manufacturing` |
| Byproducts & Sideproducts | `products` |
| Hazards | `hazards` |
| Environmental Impact | `environment` |
| Reusability & Recycling | `reusability` |

**Distribution** — group

| Field | Key |
|---|---|
| Trade & Market | `market` |
| Storage | `storage` |
| Law & Regulation | `regulation` |

### Sidebar Top

Periodicity Widget (`periodicityWidget`), Element Number (`elementNumber`),
Element Abbreviation (`elementAbbreviation`), Element Weight (`elementWeight`),
Portrait Image (`portrait`), Sidebar Top (`sidebarcontent`).

### Sidebar Panel

| Field | Key | Input |
|---|---|---|
| Sidebar Panel Top | `sidepanelcontenttop` | textarea |
| Type | `type` | choicesList |
| Value | `value` | input |
| Rarity | `rarity` | input |
| Odor (smell) | `odor` | input |
| Taste | `taste` | input |
| Color | `colour` | input |
| Boiling / Condensation Point | `meltingpoint` | input |
| Melting / Freezing Point | `freezingpoint` | input |
| Density | `density` | input |
| Common found State | `commonState` | input |
| Related Locations | `locations` | search → Location (multi) |
| Related Species | `species` | search → Species (multi) |
| Related Items | `items` | search → Item (multi) |
| Related Technologies | `technologies` | search → Technology (multi) |
| Related Professions | `professions` | search → Profession (multi) |
| Sidebar Panel Bottom | `sidepanelcontent` | textarea |
| Element Abbreviation | `elementAbbreviation` | input |
| Element proton number | `elementNumber` | input |
| Element Weight | `elementWeight` | input |
| Credits | `credits` | textarea |

---

## Technology — Technology

### Body

| Field | Key |
|---|---|
| Article Content | `content` |
| Utility | `utility` |
| Manufacturing | `manufacturing` |
| Social Impact | `socialImpact` |
| Footnotes | `footnotes` |

### Sidebar Panel

| Field | Key | Input |
|---|---|---|
| Sidebar Panel Top | `sidepanelcontenttop` | textarea |
| Parent Technologies | `parents` | search → Technology (multi) | not on the editor page, never returned by the API |
| Children Technologies | `children` | placeholder | not on the editor page, never returned by the API |
| Inventor | `inventor` | textarea |
| Access/Availablity | `access` | textarea |
| Complexity | `complexity` | textarea |
| Discovery | `discovery` | textarea |
| Related Items | `items` | search → Item (multi) | not on the editor page, never returned by the API |
| Related Materials | `materials` | search → Material (multi) | not on the editor page, never returned by the API |
| Related Vehicles | `usedInVehicles` | search → Vehicle (multi) | not on the editor page, never returned by the API |
| Related Species | `relatedSpecies` | search → Species (multi) |
| Sidebar Panel Bottom | `sidepanelcontent` | textarea |
| Credits | `credits` | textarea |
| Parent technologies | `parentsTech` | search → Technology (multi) |

No Portrait Image on this template.

---

## Vehicle — Vehicle

Portrait Image is available on this template (`portrait`).

### Body

| Field | Key |
|---|---|
| Article Content | `content` |
| Power Generation | `power` |
| Propulsion | `propulsion` |
| Weapons & Armament | `armament` |
| Armor and defense | `defenses` |
| Communication Tools & Systems | `communication` |
| Sensors | `sensors` |
| Additional & auxiliary systems | `systems` |
| Hangars & docked vessels | `hangar` |
| Footnotes | `footnotes` |

### Sidebar Panel

| Field | Key | Input |
|---|---|---|
| Sidebar Panel Top | `sidepanelcontenttop` | textarea |
| Class | `parent` | search → Vehicle |
| Used by | `children` | placeholder |
| Nickname | `nickname` | input |
| Designation | `designation` | input |
| Motto | `motto` | input |
| Compartments | `rooms` | search → Location (multi) | not on the editor page, never returned by the API |
| Manufacturer | `manufacturer` | search → Organization |
| Creation Date | `vehicleCreationDate` | input |
| Decommission Date | `vehicleDecommissionDate` | input |
| Destruction Date | `vehicleDestructionDate` | input |
| Owner | `owner` | search → Person |
| Crew | `crew` | search → Person (multi) | not on the editor page, never returned by the API |
| Owning Organization | `organization` | search → Organization |
| Military Formation Usage | `militaryFormationsUsage` | search → Formation (multi) |
| Current location | `vehicleLocation` | search → Location |
| Related Myths | `myths` | search → Myth | not on the editor page, never returned by the API |
| Related Professions | `professions` | search → Profession | not on the editor page, never returned by the API |
| Price | `price` | input |
| Rarity | `rarity` | input |
| Related Technologies | `technologiesUsed` | search → Technology (multi) |
| Width | `beam` | input |
| Length | `length` | input |
| Height | `height` | input |
| Weight | `weight` | input |
| Speed | `speed` | input |
| Complement / Crew | `compliment` | input |
| Cargo & Passenger Capacity | `cargocapacity` | input |
| Sidebar Panel Bottom | `sidepanelcontent` | textarea |

---

## Spell — Spell

### Body

| Field | Key |
|---|---|
| Article Content | `content` |
| Effect | `effect` |
| Side/Secondary Effects | `sideeffects` |
| Manifestation | `manifestation` |
| Source | `source` |
| Discovery | `discovery` |
| Footnotes | `footnotes` |

### Sidebar Panel

| Field | Key | Input |
|---|---|---|
| Sidebar Panel Top | `sidepanelcontenttop` | textarea |
| Related Deity/Higher Power | `deity` | search → Person |
| Related Organizations | `relatedorganizations` | search → Organization (multi) |
| Material Components | `material` | textarea |
| Gestures & Rituals | `gestures` | textarea |
| Related Discipline | `discipline` | input |
| Related School | `school` | input |
| Related Element | `element` | input |
| Effect Duration | `duration` | input |
| Casting Time | `castingtime` | input |
| Range | `spellrange` | input |
| Level | `level` | input |
| Applied Restrictions | `restrictions` | textarea |
| Sidebar Panel Bottom | `sidepanelcontent` | textarea |
| Credits | `credits` | textarea |
---

## Condition — Condition

### Body

| Field | Key | Editor prompt |
|---|---|---|
| Article Content | `content` |  |
| Transmission & Vectors | `transmissionvectors` | How the agent is transmitted, and at which stage it becomes infectious. |
| Cause | `causes` | The beginning of the cycle; environmental factors and optimal conditions. |
| Symptoms | `symptoms` | Physical and mental manifestations. |
| Treatment | `treatment` | Steps to heal or subdue it; whether a cure exists and its cost. |
| Prognosis | `prognosis` | Likely course, outcomes, stages, life expectancy. |
| Sequela | `sequela` | Later complications and susceptibilities. |
| Affected Groups | `affectedgroups` | Age, body type, genetic predisposition, sex, habits, profession. |
| Hosts and carriers | `hosts` | Which fauna or flora carry it, and whether they are affected. |
| Prevention | `prevention` | Vaccines, amulets, medication. |
| Epidemiology | `epidimiology` | How it spreads; what causes outbreaks. |
| History | `history` | First recorded case; major outbreaks; famous sufferers. |
| Cultural Reception | `reception` | Whether victims are revered, feared or ostracized. |
| Footnotes | `footnotes` |  |

### Sidebar Panel

| Field | Key | Input |
|---|---|---|
| Sidebar Panel Top | `sidepanelcontenttop` | textarea |
| Type | `type` | choicesList |
| Parent | `parent` | search → Condition |
| Children | `children` | — | not on the editor page, never returned by the API |
| Origin | `origin` | choicesList |
| Cycle | `cycle` | choicesList |
| Rarity | `rarity` | choicesList |
| Affected Species | `species` | search → Species |
| Compounds | `compounds` | — | not on the editor page, never returned by the API |
| People | `people` | — | not on the editor page, never returned by the API |
| Sidebar Panel Bottom | `sidepanelcontent` | textarea |
| Credits | `credits` | textarea |

---

## MilitaryConflict — Conflict

Body: Article Content, two groups, then Footnotes.

**The Conflict** — group

| Field | Key |
|---|---|
| Prelude | `prelude` |
| Deployment | `deployment` |
| Battlefield | `battlefield` |
| Conditions | `conditions` |
| Engagement | `engagement` |
| Outcome / Short-term effects | `outcome` |
| Aftermath / Long-term effects | `aftermath` |

**Historical Significance** — group

| Field | Key |
|---|---|
| Historical Significance | `history` |
| Legacy | `legacy` |
| Literature | `literature` |
| Technology | `technology` |

### Sidebar Panel

| Field | Key | Input |
|---|---|---|
| Sidebar Panel Top | `sidepanelcontenttop` | textarea |
| Parent Conflict | `parent` | search → MilitaryConflict |
| Conflict Type | `type` | choicesList |
| Location type | `battlefieldtype` | choicesList |
| Start Date | `startingDate` | input |
| End Date | `endingDate` | input |
| Result | `result` | input |
| Location | `location` | search → Location |
| Sidebar Panel Bottom | `sidepanelcontent` | textarea |

### Sidebar Bottom

Maps (`maps`, search → Map, multi), Sidebar Bottom (`sidebarcontentbottom`).

This is the template for the Barbarian Wars, the Long War, and the War of the Thrones.

---

## Formation — Military Formation

Body: Article Content, two groups, then History and Historical Loyalties. Footnotes sits in
the Footer on this template, not the Body.

**Composition** — group

| Field | Key | Editor prompt |
|---|---|---|
| Manpower | `manpower` | How many people are part of this formation, including supply chain. |
| Equipment | `equipment` | Tools, medical kit, survival gear, cooking equipment. |
| Weaponry | `weaponry` | Weapons carried or available, including last-resort ones. |
| Vehicles | `vehicles` | Which vehicles, how many, and who uses them. |
| Command structure | `structure` | Command, administrative and strategic bodies. |
| Tactics | `tactics` | How it gains advantage, and in which circumstances. |
| Training | `training` | Training to join, and maintenance training. |

**Logistics** — group

| Field | Key | Editor prompt |
|---|---|---|
| Logistical Support | `logistics` | What keeps it mobile, and which sections provide it. |
| Auxilia | `support` | Divisions outside the formation that may assist. |
| Upkeep | `upkeep` | Cost in money, equipment and supplies. |
| Recruitment | `recruitment` | Requirements and rituals for joining. |

| Field | Key | Editor prompt |
|---|---|---|
| History | `history` | Cultural impact and legacy in world history. |
| Historical Loyalties | `loyalties` | Who the formation was loyal to over time. |

### Footer

Footnotes (`footnotes`), Full Width Footer, Author Notes, Type.

### Sidebar

| Field | Key | Input |
|---|---|---|
| Flag / Banner Image | `flag` | image |
| Sidebar Top | `sidebarcontent` | textarea |
| Sidebar Panel Top | `sidepanelcontenttop` | textarea |
| Type | `type` | choicesList |
| Founding Date | `foundingDate` | input |
| Dissolution Date | `dissolutionDate` | input |
| Overall training Level | `trainingLevel` | choicesList |
| Assumed Veterancy | `veterancy` | choicesList |
| Parent Formation | `parent` | search → Formation |
| Used by (Related Organizations) | `relatedorganizations` | search → Organization (multi) |
| Vehicles Used | `vehiclesUsed` | search → Vehicle (multi) | not on the editor page, never returned by the API |
| Related Ranks | `relatedranks` | search → Rank (multi) |
| Sidebar Panel Bottom | `sidepanelcontent` | textarea |
| Sidebar Bottom | `sidebarcontentbottom` | textarea |

---

## Rank — Title

### Body

| Field | Key |
|---|---|
| Article Content | `content` |
| Qualifications | `qualifications` |
| Requirements | `requirements` |
| Appointment | `appointment` |
| Duties | `duties` |
| Responsibilities | `responsibilities` |
| Benefits | `benefits` |
| Accoutrements & Equipment | `equipment` |
| Removal or Dismissal | `removal` |
| History | `history` |
| Cultural Significance | `culturalSignificance` |
| Notable Holders | `notableHolders` |
| Footnotes | `footnotes` |

### Sidebar Panel

| Field | Key | Input |
|---|---|---|
| Sidebar Panel Top | `sidepanelcontenttop` | textarea |
| Comparative Weight | `weight` | number |
| Type | `type` | choicesList |
| Status | `rankStatus` | input |
| Creation | `rankCreation` | input |
| Form of Address | `formofaddress` | input |
| Alternative Names | `alternativeTitle` | input |
| Equates to | `equatesTo` | input |
| Source of Authority | `authoritySource` | input |
| Length of Term | `lengthOfTerm` | input |
| First Holder | `firstholder` | search → Person |
| Current Holders | `currentHolders` | search → Person (multi) |
| Past Holders | `pastHolders` | search → Person (multi) |
| Report to... | `parent` | search → Rank |
| Related Locations | `relatedlocations` | search → Location (multi) |
| Related Organizations | `relatedorganizations` | search → Organization (multi) |
| Related Professions | `professions` | search → Profession (multi) | not on the editor page, never returned by the API |
| Related Military Formations | `rankformations` | search → Formation (multi) | not on the editor page, never returned by the API |
| Sidebar Panel Bottom | `sidepanelcontent` | textarea |

Portrait Image is available on this template.

---

## Profession — Profession

Body: Article Content, three groups, then Footnotes.

**Career** — group

| Field | Key |
|---|---|
| Qualifications | `qualifications` |
| Career Progression | `structure` |
| Payment & Reimbursement | `pay` |
| Benefits | `benefits` |

**Perception** — group

| Field | Key |
|---|---|
| Purpose | `purpose` |
| Social Status | `socialStatus` |
| Demographics | `demographics` |
| History | `history` |

**Operations** — group

| Field | Key |
|---|---|
| Tools | `tools` |
| Materials | `materials` |
| Workplace | `workplace` |
| Provided Services | `services` |
| Hazards | `hazards` |

### Sidebar Panel

| Field | Key | Input |
|---|---|---|
| Sidebar Panel Top | `sidepanelcontenttop` | textarea |
| Alternative Names | `alternativeNames` | input |
| Type | `type` | choicesList |
| Demand | `demand` | input |
| Legality | `legality` | textarea |
| Famous in the Field | `holders` | search → Person (multi) |
| Other Associated Professions | `relatedprofessions` | search → Profession (multi) |
| Related Locations | `relatedlocations` | search → Location (multi) |
| Used By | `relatedorganizations` | search → Organization (multi) |
| Ranks & Titles | `relatedranks` | search → Rank (multi) |
| Related Vehicles | `relatedvehicles` | search → Vehicle (multi) |
| Related Technologies | `relatedtechnologies` | search → Technology (multi) |
| Related Materials | `rawmaterials` | search → Material (multi) | not on the editor page, never returned by the API |
| Sidebar Panel Bottom | `sidepanelcontent` | textarea |
| Credits | `credits` | textarea |

---

## Language — Language

### Body

| Field | Key |
|---|---|
| Article Content | `content` |
| Writing System | `alphabet` |
| Geographic distribution | `geographicdistribution` |
| Phonology | `phonology` |
| Morphology | `morphology` |
| Syntax | `syntax` |
| Vocabulary | `vocabulary` |
| Phonetics | `phonetics` |
| Tenses | `tenses` |
| Sentence Structure | `sentenceStructure` |
| Adjective Order | `adjectiveOrder` |
| Structural Markers | `structuralMarkers` |
| Footnotes | `footnotes` |

### Sidebar Panel

| Field | Key | Input |
|---|---|---|
| Sidebar Panel Top | `sidepanelcontenttop` | textarea |
| Parent Languages | `parents` | search → Language (multi) |
| Spoken by | `ethnicities` | search → Ethnicity (multi) |
| Common Phrases | `phrases` | textarea |
| Common Female Names | `femalenames` | textarea |
| Common Male Names | `malenames` | textarea |
| Common Unisex Names | `unisexnames` | textarea |
| Common Family Names | `familynames` | textarea |
| Sidebar Panel Bottom | `sidepanelcontent` | textarea |

---

## Law — Natural Law

### Body

| Field | Key | Editor prompt |
|---|---|---|
| Article Content | `content` |  |
| Manifestation / Visualization | `manifestation` | How the phenomenon manifests itself. |
| Localization | `localization` | Whether it is limited to a specific area, and why. |
| Footnotes | `footnotes` |  |
| Credits | `credits` | textarea |

### Sidebar Panel

Sidebar Panel Top, Type (`lawtype`, choicesList), Sidebar Panel Bottom.

This is the template for the Five Elements and their vulnerability relationships, if they
are ever written up as articles.

---

## Myth — Myth

### Body

| Field | Key |
|---|---|
| Article Content | `content` |
| Summary | `summary` |
| Historical Basis | `historicalbasis` |
| Spread / Apocrypha | `spread` |
| Variations | `variations` |
| Cultural Reception | `culturalreception` |
| In Literature | `literature` |
| In Art | `art` |
| Footnotes | `footnotes` |

### Sidebar Panel

| Field | Key | Input |
|---|---|---|
| Sidebar Panel Top | `sidepanelcontenttop` | textarea |
| Date of recording | `dateofrecording` | input |
| Date of Setting | `dateofsetting` | input |
| Telling / Related Prose | `telling` | search → Prose |
| Related Ethnicities | `ethnicities` | search → Ethnicity (multi) |
| Related Species | `species` | search → Species (multi) |
| Related Locations | `locations` | search → Location (multi) |
| Related People | `people` | search → Person (multi) |
| Related Organizations | `organizations` | search → Organization (multi) |
| Related Items | `items` | search → Item (multi) |
| Related Vehicles | `vehicles` | search → Vehicle (multi) |
| Sidebar Panel Bottom | `sidepanelcontent` | textarea |
| Credits | `credits` | textarea |

---

## Document — Document

Body: Article Content, Purpose (`purpose`), two groups, then Footnotes.

**Document Structure** — group

| Field | Key | Editor prompt |
|---|---|---|
| Clauses | `clauses` | How content is divided and categorized. |
| Caveats | `caveats` | Parameters and consequences of actions the document defines. |
| References | `textreferences` | Other documents referenced, and in what capacity. |
| Publication Status | `publicity` | Public, private, or secret. |
| Legal Status | `legality` | Under which laws and jurisdiction it is valid. |

**Historical Details** — group

| Field | Key | Editor prompt |
|---|---|---|
| Background | `background` | Cultural, historical and political background. |
| History | `history` | History preceding or attached to the document. |
| Public Reaction | `publicreaction` | How the public received it. |
| Legacy | `legacy` | Long-lasting repercussions and precedent set. |
| Term | `term` | Effective duration of the document's content. |

### Sidebar Top

Contents (`contents`, widget — the document's actual text or image), Sidebar Top.

### Sidebar Panel

| Field | Key | Input |
|---|---|---|
| Sidebar Panel Top | `sidepanelcontenttop` | textarea |
| Type | `type` | choicesList |
| Medium | `medium` | choicesList |
| Authoring Date | `authoringDate` | input |
| Ratification Date | `ratificationDate` | input |
| Expiration Date | `expirationDate` | input |
| Related Myth | `myth` | search → Myth |
| Related Location | `relatedlocation` | search → Location |
| Document authors | `documentauthors` | search → Person (multi) |
| Signatories (Characters) | `signatorycharacters` | search → Person (multi) |
| Signatories (Organizations) | `signatoryorganizations` | search → Organization (multi) |
| Sidebar Panel Bottom | `sidepanelcontent` | textarea |
| Purpose | `purpose` |  |
| Contents | `contents` |  |
| Credits | `credits` | textarea |

This is the template for treaties and charters.

---

## Plot — Plot

Body: Article Content, Plot points/Scenes (`scenes`), Themes (`themes`), four groups, then
Footnotes.

**Structure** — group: Exposition (`exposition`), Conflict (`conflict`), Rising Action
(`risingaction`), Climax (`climax`), Falling Action (`fallingaction`), Resolution
(`resolution`).

**Components** — group: Goals (`goals`), Hooks (`hooks`), Stakes (`stakes`), Moral
Quandaries (`moralquandaries`), Cruel Tricks (`crueltricks`), Red Herrings (`redherrings`).

**Relations** — group: Protagonists (`protagonists`), Allies (`allies`),
Neutrals/Bystanders (`neutrals`), Competitors (`competitors`), Adversaries (`adversaries`).

**Backdrops** — group: Locations (`locations`), Threats (`threats`), Encounters
(`encounters`), Past Events (`pastevents`).

### Sidebar Panel

| Field | Key | Input |
|---|---|---|
| Sidebar Panel Top | `sidepanelcontenttop` | textarea |
| Completion Date | `completionDate` | input |
| Plot/Story Type | `type` | input |
| Parent Plot | `parent` | search → Plot |
| Subplots | `children` | search → Plot (multi) | not on the editor page, never returned by the API |
| Related Characters | `relatedpeople` | search → Person (multi) |
| Related Organizations | `relatedorganizations` | search → Organization (multi) |
| Related Locations | `relatedlocations` | search → Location (multi) |
| Related Session Reports | `reports` | search → Report (multi) | not on the editor page, never returned by the API |
| Sidebar Panel Bottom | `sidepanelcontent` | textarea |
| Sub-Structures (Scenes) | `scenes` | textarea |
| Themes | `themes` | textarea |
| Exposition | `exposition` | textarea |
| Conflict | `conflict` | textarea |
| Rising Action | `risingaction` | textarea |
| Climax | `climax` | textarea |
| Falling Action | `fallingaction` | textarea |
| Resolution | `resolution` | textarea |
| Goals | `goals` | textarea |
| Hooks | `hooks` | textarea |
| Stakes | `stakes` | textarea |
| Moral Quandaries | `moralquandaries` | textarea |
| Cruel Tricks | `crueltricks` | textarea |
| Red Herrings | `redherrings` | textarea |
| Protagonists | `protagonists` | textarea |
| Allies | `allies` | textarea |
| Neutrals | `neutrals` | textarea |
| Competitors | `competitors` | textarea |
| Adversaries | `adversaries` | textarea |
| Locations | `locations` | search → Location (multi) |
| Threats | `threats` | textarea |
| Encounter | `encounters` | textarea |
| Past Events / Histories | `pastevents` | textarea |
| Credits | `credits` | textarea |

---

## Prose — Prose

The shortest template. Header carries Icon, Title, Pronunciation, Subheading and Credits —
no Storyteller Seeds. There is no sidebar at all.

### Body

| Field | Key |
|---|---|
| Prose | `prose` |
| Commentary | `sidenotes` |
| Footnotes | `footnotes` |
| Credits | `credits` | textarea |

### Footer

Full Width Footer, Author Notes, Type.

---

## Report — Session Report

### Body

| Field | Key |
|---|---|
| Article Content | `content` |
| Rewards Granted | `rewards` |
| Missions/Quests Completed | `quests` |
| Character(s) Interacted with | `interactions` |
| Created Content | `createdContent` |
| Related Reports | `relatedReports` |
| Notes / Extra Material | `reportNotes` |
| Footnotes | `footnotes` |

### Sidebar Panel

| Field | Key | Input |
|---|---|---|
| Sidebar Panel Top | `sidepanelcontenttop` | textarea |
| Report Date | `reportDate` | date |
| Primary Location | `primarygeographicLocation` | search → Location (multi) |
| Secondary Location | `secondarygeographicLocation` | search → Location (multi) |
| Related plots | `plots` | search → Plot (multi) |
| Related Characters | `relatedPersons` | search → Person (multi) |
| Sidebar Panel Bottom | `sidepanelcontent` | textarea |
| Related Campaign Session | `session` | choicesList |
| Credits | `credits` | textarea |
