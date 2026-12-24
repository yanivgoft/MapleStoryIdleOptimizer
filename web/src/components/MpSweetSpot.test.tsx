import { expect, test } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MpSweetSpot } from "./Results";

test("the MP sweet spot names the three thresholds and the player's own Total MP", () => {
  const html = renderToStaticMarkup(<MpSweetSpot spot={{ full: null, amp: 9305, icy: 26764 }} totalMp={6000} />);
  expect(html).toContain("MP sweet spot");
  expect(html).toContain("35% (Element Amplification) or more");
  expect(html).toContain("You have 6,000");
  expect(html).toContain("75% MP");
  const warrior = renderToStaticMarkup(<MpSweetSpot spot={{ full: 7415, amp: null, icy: null }} totalMp={0} />);
  expect(warrior).toContain("every cast is paid for");
  expect(warrior).not.toContain("You have");
  expect(renderToStaticMarkup(<MpSweetSpot spot={undefined} totalMp={1} />)).toBe("");
  expect(renderToStaticMarkup(<MpSweetSpot spot={{ full: null, amp: null, icy: null }} totalMp={1} />)).toBe("");
});
