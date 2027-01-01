// The one table of campaign maps. bridge.cpp, UE (AshenMaps.h) and Python
// (Bridge/levels.py, Tools/maps.py) all read this file: a new map is one row.
//
// The row's position is its AR04 map number, so rows are only ever added at the
// end. At most 64 rows, plain ASCII, one row per line.
//   name    map name in Source and in saves; Private/<name>/ holds the scene
//   tag     prefix of its own data: Private/<tag>*, /Game/<tag>*. A full name
//           (L02B1): only L01_A and L02_A keep the short ones they started with
//   mark    replaces RB01 in the sample header, four characters, unique
//   folder  the BSP is RB_HOST/game/<folder>/maps/<name>.bsp
//   ready   1: UE has its data. 0: the game says that the map is not ready yet,
//           nothing is drawn and its saves are kept but not loaded
//   living  1: NP01 also carries living characters
//   day     1: overcast day with the street light grid (AshenSky, AshenGrade)
//
//        name     tag      mark    folder            ready living day
ASHEN_MAP("L00",   "L00",   "RB01", "ashen_r2",       1,    0,     0)
ASHEN_MAP("L01_A", "L01",   "RB1A", "ashen_scenery",  1,    0,     1)
ASHEN_MAP("L02_A", "L02",   "RB2A", "ashen_scenery",  1,    1,     1)
ASHEN_MAP("L02_B1","L02B1", "RM03", "ashen_scenery",  1,    1,     0)
ASHEN_MAP("L02_B2","L02B2", "RM04", "ashen_scenery",  1,    1,     0)
ASHEN_MAP("L03_A", "L03A",  "RM05", "ashen_scenery",  1,    1,     0)
ASHEN_MAP("L03_B", "L03B",  "RM06", "ashen_scenery",  1,    1,     0)
ASHEN_MAP("L04_B", "L04B",  "RM07", "ashen_scenery",  1,    1,     0)
ASHEN_MAP("L05_A", "L05A",  "RM08", "ashen_scenery",  1,    1,     0)
ASHEN_MAP("L05_B", "L05B",  "RM09", "ashen_scenery",  1,    1,     0)
ASHEN_MAP("L05_C", "L05C",  "RM10", "ashen_scenery",  1,    1,     0)
ASHEN_MAP("L06_A", "L06A",  "RM11", "ashen_scenery",  1,    1,     0)
ASHEN_MAP("L06_B", "L06B",  "RM12", "ashen_scenery",  1,    1,     0)
ASHEN_MAP("L06_C", "L06C",  "RM13", "ashen_scenery",  1,    1,     0)
ASHEN_MAP("L06_D", "L06D",  "RM14", "ashen_scenery",  1,    1,     0)
ASHEN_MAP("L07_A", "L07A",  "RM15", "ashen_scenery",  1,    1,     0)
ASHEN_MAP("L07_B", "L07B",  "RM16", "ashen_scenery",  1,    1,     0)
ASHEN_MAP("L08_A1","L08A1", "RM17", "ashen_scenery",  1,    1,     0)
ASHEN_MAP("L08_A2","L08A2", "RM18", "ashen_scenery",  1,    1,     0)
ASHEN_MAP("L08_B", "L08B",  "RM19", "ashen_scenery",  1,    1,     0)
ASHEN_MAP("L09_A", "L09A",  "RM20", "ashen_scenery",  1,    1,     0)
ASHEN_MAP("L09_D", "L09D",  "RM21", "ashen_scenery",  1,    1,     0)
ASHEN_MAP("L10_A", "L10A",  "RM22", "ashen_scenery",  1,    1,     0)
ASHEN_MAP("L10_B", "L10B",  "RM23", "ashen_campaign", 1,    1,     0)
ASHEN_MAP("L10_C", "L10C",  "RM24", "ashen_scenery",  1,    1,     0)
ASHEN_MAP("L11_A", "L11A",  "RM25", "ashen_scenery",  1,    1,     0)
ASHEN_MAP("L11_B1","L11B1", "RM26", "ashen_scenery",  1,    1,     0)
ASHEN_MAP("L11_B2","L11B2", "RM27", "ashen_scenery",  1,    1,     0)
ASHEN_MAP("L11_C", "L11C",  "RM28", "ashen_scenery",  1,    1,     0)
ASHEN_MAP("L12_A", "L12A",  "RM29", "ashen_scenery",  1,    1,     0)
ASHEN_MAP("L12_B", "L12B",  "RM30", "ashen_scenery",  1,    1,     0)
ASHEN_MAP("L12_C", "L12C",  "RM31", "ashen_scenery",  1,    1,     0)
