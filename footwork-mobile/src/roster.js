import { publicAsset } from "./publicAsset.js";
// Order and localized artwork from the zh-hans character selector on streetfighter.com.
export const lineup = [
  "Ryu",
  "Luke",
  "Jamie",
  "Chun-Li",
  "Guile",
  "Kimberly",
  "Juri",
  "Ken",
  "Blanka",
  "Dhalsim",
  "E.Honda",
  "Dee Jay",
  "Manon",
  "Marisa",
  "JP",
  "Zangief",
  "Lily",
  "Cammy",
  "Rashid",
  "A.K.I.",
  "Ed",
  "Akuma",
  "M.Bison",
  "Terry",
  "Mai",
  "Elena",
  "Sagat",
  "C.Viper",
  "Alex",
  "Ingrid",
  "Yasmine",
  "Arjun",
  "Tifa",
];
export function card(c, active = false) {
  const id =
    { Akuma: "22_gouki", "M.Bison": "23_vega" }[c] ?? lineup.indexOf(c) + 1;
  return publicAsset("cards/select_character" + id + (active ? "_over" : "") + ".png");
}
