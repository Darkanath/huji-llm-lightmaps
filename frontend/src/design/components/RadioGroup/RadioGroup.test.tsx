import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { RadioGroup, type RadioGroupProps } from "./RadioGroup";

type Groups = RadioGroupProps["groups"];

const groups: Groups = [
  {
    id: "first",
    legend: "First maker",
    options: [
      { value: "a1", label: "Alpha One", description: "Quick" },
      { value: "a2", label: "Alpha Two", description: "Even", trailing: <span>Last used</span> },
      { value: "a3", label: "Alpha Three" },
    ],
  },
  {
    id: "second",
    legend: "Second maker",
    disabledReason: "No key",
    options: [
      { value: "b1", label: "Beta One", description: "Quick" },
      { value: "b2", label: "Beta Two" },
    ],
  },
  {
    id: "third",
    legend: "Third maker",
    options: [{ value: "c1", label: "Gamma One", trailing: <span>New</span> }],
  },
];

/** Options with a mark between the label and the description. */
const marked: Groups = [
  {
    id: "marked",
    legend: "Marked",
    options: [
      { value: "m1", label: "Gamma Two", mark: <span>Last used</span>, description: "Slow", trailing: <span>New</span> },
      { value: "m2", label: "Gamma Three", mark: <span>Last used</span> },
      { value: "m3", label: "Gamma Four", description: "Quick" },
    ],
  },
];

function Harness(props: {
  initial?: string | null;
  onChange?: (value: string) => void;
  locked?: boolean;
  lockedReason?: string;
  groups?: Groups;
}) {
  const [value, setValue] = useState<string | null>(props.initial ?? null);
  return (
    <>
      <button type="button">Before</button>
      <RadioGroup
        name="choice"
        label="Choices"
        groups={props.groups ?? groups}
        value={value}
        onChange={(next) => {
          props.onChange?.(next);
          setValue(next);
        }}
        locked={props.locked}
        lockedReason={props.lockedReason}
      />
      <button type="button">After</button>
    </>
  );
}

const radio = (name: string) => screen.getByRole<HTMLInputElement>("radio", { name });
const focused = () => document.activeElement;
const describedBy = (element: Element): string =>
  (element.getAttribute("aria-describedby") ?? "")
    .split(/\s+/)
    .filter(Boolean)
    .map((id) => document.getElementById(id)?.textContent ?? "")
    .join(" | ");

describe("RadioGroup", () => {
  it("is one named list of native radios that share one name", () => {
    render(<Harness />);
    const list = screen.getByRole("radiogroup", { name: "Choices" });
    const radios = within(list).getAllByRole<HTMLInputElement>("radio");
    expect(radios.length).toBe(6);
    for (const input of radios) {
      expect(input.tagName).toBe("INPUT");
      expect(input.type).toBe("radio");
      expect(input.name).toBe("choice");
    }
    expect(radios.map((input) => input.value)).toEqual(["a1", "a2", "a3", "b1", "b2", "c1"]);
  });

  it("puts each group in a fieldset named by its legend", () => {
    render(<Harness />);
    const first = screen.getByRole("group", { name: "First maker" });
    expect(first.tagName).toBe("FIELDSET");
    expect(first.querySelector("legend")?.textContent).toBe("First maker");
    expect(within(first).getAllByRole("radio").length).toBe(3);
    expect(within(screen.getByRole("group", { name: "Third maker" })).getAllByRole("radio").length).toBe(1);
  });

  it("names an option by its label alone and describes it by its description and trailing content", () => {
    render(<Harness />);
    expect(describedBy(radio("Alpha One"))).toBe("Quick");
    expect(describedBy(radio("Alpha Two"))).toBe("Even | Last used");
    expect(describedBy(radio("Gamma One"))).toBe("New");
    expect(radio("Alpha Three").hasAttribute("aria-describedby")).toBe(false);
  });

  it("shows a mark between the label and the description, and reads it first", () => {
    render(<RadioGroup name="marked" label="Marked options" groups={marked} value="m1" onChange={() => {}} />);
    const all = radio("Gamma Two").closest("label");
    expect(all?.textContent).toBe("Gamma TwoLast usedSlowNew");
    expect([...(all?.querySelectorAll("[data-slot]") ?? [])].map((slot) => slot.getAttribute("data-slot"))).toEqual([
      "mark",
      "description",
      "trailing",
    ]);
    expect(describedBy(radio("Gamma Two"))).toBe("Last used | Slow | New");
    expect(describedBy(radio("Gamma Three"))).toBe("Last used");
    expect(radio("Gamma Four").closest("label")?.querySelector("[data-slot='mark']")).toBe(null);
  });

  it("shows the description before the trailing content, and nothing in place of an absent one", () => {
    render(<Harness />);
    const both = radio("Alpha Two").closest("label");
    expect(both?.textContent).toBe("Alpha TwoEvenLast used");
    expect(both?.querySelectorAll("[data-slot]").length).toBe(2);
    const none = radio("Alpha Three").closest("label");
    expect(none?.textContent).toBe("Alpha Three");
    expect(none?.querySelectorAll("[data-slot]").length).toBe(0);
    const trailingOnly = radio("Gamma One").closest("label");
    expect(trailingOnly?.querySelector("[data-slot='description']")).toBe(null);
    expect(trailingOnly?.querySelector("[data-slot='trailing']")?.textContent).toBe("New");
  });

  it("checks the option whose value is given, and none when the value is null", () => {
    const { unmount } = render(<Harness initial="a2" />);
    expect(radio("Alpha Two").checked).toBe(true);
    expect(screen.getAllByRole<HTMLInputElement>("radio").filter((input) => input.checked).length).toBe(1);
    unmount();
    render(<Harness />);
    expect(screen.getAllByRole<HTMLInputElement>("radio").filter((input) => input.checked).length).toBe(0);
  });

  it("selects with a click on the row and with Space", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<Harness onChange={onChange} />);
    await user.click(screen.getByText("Alpha Three"));
    expect(onChange.mock.calls).toEqual([["a3"]]);
    expect(radio("Alpha Three").checked).toBe(true);
    radio("Alpha One").focus();
    await user.keyboard(" ");
    expect(onChange.mock.calls).toEqual([["a3"], ["a1"]]);
    expect(radio("Alpha One").checked).toBe(true);
  });

  it("is entered and left with one Tab, at the selected option", async () => {
    const user = userEvent.setup();
    render(<Harness initial="a2" />);
    await user.tab();
    expect(focused()).toBe(screen.getByRole("button", { name: "Before" }));
    await user.tab();
    expect(focused()).toBe(radio("Alpha Two"));
    await user.tab();
    expect(focused()).toBe(screen.getByRole("button", { name: "After" }));
    await user.tab({ shift: true });
    expect(focused()).toBe(radio("Alpha Two"));
    await user.tab({ shift: true });
    expect(focused()).toBe(screen.getByRole("button", { name: "Before" }));
  });

  it("is entered at the first selectable option when nothing is selected, without selecting it", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    const reordered = [groups[1], groups[0], groups[2]].filter((group) => group !== undefined);
    render(<Harness groups={reordered} onChange={onChange} />);
    await user.tab();
    await user.tab();
    expect(focused()).toBe(radio("Alpha One"));
    expect(onChange.mock.calls.length).toBe(0);
    await user.tab();
    expect(focused()).toBe(screen.getByRole("button", { name: "After" }));
  });

  it("moves and selects with the arrow keys across groups, skipping a disabled group, and wraps", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<Harness initial="a2" onChange={onChange} />);
    await user.tab();
    await user.tab();
    await user.keyboard("{ArrowDown}");
    expect(focused()).toBe(radio("Alpha Three"));
    await user.keyboard("{ArrowDown}");
    expect(focused()).toBe(radio("Gamma One"));
    expect(radio("Gamma One").checked).toBe(true);
    await user.keyboard("{ArrowRight}");
    expect(focused()).toBe(radio("Alpha One"));
    await user.keyboard("{ArrowUp}");
    expect(focused()).toBe(radio("Gamma One"));
    await user.keyboard("{ArrowLeft}");
    expect(focused()).toBe(radio("Alpha Three"));
    expect(onChange.mock.calls.map(([value]) => value)).toEqual(["a3", "c1", "a1", "c1", "a3"]);
    expect(radio("Beta One").checked).toBe(false);
    await user.tab();
    expect(focused()).toBe(screen.getByRole("button", { name: "After" }));
  });

  it("keeps a disabled group listed, with the reason in its legend, and none of it selectable", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<Harness onChange={onChange} />);
    const group = screen.getByRole<HTMLFieldSetElement>("group", { name: /Second maker/ });
    expect(group.disabled).toBe(true);
    const legend = group.querySelector("legend");
    expect(legend?.textContent).toContain("Second maker");
    expect(legend?.textContent).toContain("No key");
    const inside = within(group).getAllByRole<HTMLInputElement>("radio");
    expect(inside.map((input) => input.value)).toEqual(["b1", "b2"]);
    for (const input of inside) expect(input.matches(":disabled")).toBe(true);
    expect(describedBy(radio("Beta One"))).toBe("Quick | No key");
    expect(describedBy(radio("Beta Two"))).toBe("No key");
    await user.click(screen.getByText("Beta One"));
    expect(onChange.mock.calls.length).toBe(0);
    expect(radio("Beta One").checked).toBe(false);
  });

  it("locked, with the reason shown elsewhere: is described by that element and adds no line of its own", () => {
    render(
      <>
        <RadioGroup
          name="choice"
          label="Choices"
          groups={groups}
          value="a2"
          onChange={() => undefined}
          locked
          lockedReasonId="shown-elsewhere"
        />
        <p id="shown-elsewhere">Busy for now</p>
      </>,
    );
    const list = screen.getByRole("radiogroup", { name: "Choices" });
    expect(list.getAttribute("aria-disabled")).toBe("true");
    expect(describedBy(list)).toBe("Busy for now");
    expect(list.querySelector("p")).toBeNull();
    expect(describedBy(radio("Alpha Two"))).toContain("Busy for now");
  });

  it("locked: shows the reason, keeps the selection reachable and changes nothing", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<Harness initial="a2" onChange={onChange} locked lockedReason="Busy for now" />);
    const list = screen.getByRole("radiogroup", { name: "Choices" });
    expect(list.getAttribute("aria-disabled")).toBe("true");
    expect(describedBy(list)).toBe("Busy for now");
    expect(screen.getByText("Busy for now").tagName).toBe("P");
    for (const input of screen.getAllByRole<HTMLInputElement>("radio")) {
      expect(input.getAttribute("aria-disabled")).toBe("true");
    }
    expect(radio("Alpha Two").disabled).toBe(false);
    expect(describedBy(radio("Alpha Two"))).toBe("Even | Last used | Busy for now");

    await user.tab();
    await user.tab();
    expect(focused()).toBe(radio("Alpha Two"));
    await user.keyboard(" ");
    await user.click(screen.getByText("Alpha One"));
    await user.click(radio("Alpha Three"));
    radio("Alpha Two").focus();
    await user.keyboard("{ArrowDown}");
    expect(focused()).toBe(radio("Alpha Three"));
    await user.keyboard("{ArrowDown}");
    expect(focused()).toBe(radio("Gamma One"));
    expect(onChange.mock.calls.length).toBe(0);
    expect(radio("Alpha Two").checked).toBe(true);
    expect(screen.getAllByRole<HTMLInputElement>("radio").filter((input) => input.checked).length).toBe(1);
    await user.tab();
    expect(focused()).toBe(screen.getByRole("button", { name: "After" }));
  });

  it("not locked: no reason, no aria-disabled", () => {
    render(<Harness initial="a1" />);
    const list = screen.getByRole("radiogroup", { name: "Choices" });
    expect(list.hasAttribute("aria-disabled")).toBe(false);
    expect(list.hasAttribute("aria-describedby")).toBe(false);
    expect(radio("Alpha One").hasAttribute("aria-disabled")).toBe(false);
  });
});
