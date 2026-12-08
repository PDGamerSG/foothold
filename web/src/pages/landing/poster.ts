// Kept apart from LandingCamera so the landing's first chunk can use it without three.js.

export const HERO_POSTER = "/img/massif-hero.jpg";

/**
 * Horizontal object-position of the hero poster, 0 to 1. Wide screens show it centred (the massif sits right of the
 * copy). A phone shows about a third of its width, which would leave the massif mostly off the right edge, so there
 * the crop moves right to centre the massif behind the copy. The live camera frames the same crop (posterLens).
 */
export const posterFocus = (wide: boolean): number => (wide ? 0.5 : 0.75);
