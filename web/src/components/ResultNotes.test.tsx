import { expect, test } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { Results } from "./Results";
import { fixtureFor } from "../test/fixtures";

test("the server's notes (an input that could not apply, a missing boss record) are shown, and nothing is rendered without them", () => {
  const result = fixtureFor("fp_mage").result;
  const plain = renderToStaticMarkup(<Results result={result} busy={false} stale={false} />);
  expect(plain).not.toContain("result-notes");
  const html = renderToStaticMarkup(<Results result={{ ...result, notes: ["First boss knockdown at 50 s is not before the fight ends (39 s): no knockdown is scored."] }} busy={false} stale={false} />);
  expect(html).toContain("result-notes");
  expect(html).toContain("First boss knockdown at 50 s");
});
