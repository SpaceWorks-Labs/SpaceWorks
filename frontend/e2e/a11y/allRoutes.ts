import { groups, type Screen } from "../ui-overlap/routes";

/** aud-a11y F2: the screens the axe sweep visits: every screen of the ui-overlap sweep except utility ones. */
export const a11yScreens: readonly { group: string; screen: Screen }[] = groups.flatMap(({ name, screens }) =>
  screens.filter(screen => screen.project !== "utility").map(screen => ({ group: name, screen })));
