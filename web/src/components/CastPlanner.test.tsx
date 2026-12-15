import { expect, test } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { Schedule } from "./CastPlanner";
import { kits } from "../lib/mana";

test("every class can render its MP and activation plan with a companion", () => {
  for (const classId of Object.keys(kits)) {
    const inputs = {level: 200, companion_choice: "Buccaneer", companion_level: 2};
    const html = renderToStaticMarkup(<Schedule classId={classId} inputs={inputs} duration={37} />);
    expect(html).toContain("MP needed");
    expect(html).toContain("Buccaneer");
    expect(html).not.toMatch(/NaN|>Infinity<\/td>|value="Infinity"/);
  }
});
