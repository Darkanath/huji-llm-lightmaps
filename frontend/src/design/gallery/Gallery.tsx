import { useState, type CSSProperties, type ReactNode } from "react";

import { AccordionStep } from "../components/AccordionStep/AccordionStep";
import { Badge } from "../components/Badge/Badge";
import { Button } from "../components/Button/Button";
import { Checkbox } from "../components/Checkbox/Checkbox";
import { ConfirmDialog } from "../components/ConfirmDialog/ConfirmDialog";
import { FeedLine } from "../components/FeedLine/FeedLine";
import { Legend } from "../components/Legend/Legend";
import { LightMark, PortalMark, WallMark } from "../components/Legend/marks";
import { Message } from "../components/Message/Message";
import { NumberField } from "../components/NumberField/NumberField";
import { Progress } from "../components/Progress/Progress";
import { RadioGroup } from "../components/RadioGroup/RadioGroup";
import { StatusIndicator } from "../components/StatusIndicator/StatusIndicator";
import { Switch } from "../components/Switch/Switch";
import styles from "./Gallery.module.css";
import { COLOUR_GROUPS, FONT_FAMILIES, FONT_SIZES, FONT_WEIGHTS, RADII, SPACES } from "./tokens";

/*
 * The component gallery (FR-063): every shared component in every state and variant, in
 * both themes, with the colour tokens and the type scale. All text here is sample content.
 */

type Theme = "dark" | "light";

const noop = (): void => {};

function Section({ title, note, children }: { title: string; note?: string; children: ReactNode }) {
  return (
    <section className={styles.section} aria-label={title}>
      <h2>{title}</h2>
      {note === undefined ? null : <p className={styles.sectionNote}>{note}</p>}
      {children}
    </section>
  );
}

function Specimen({
  caption,
  className,
  children,
}: {
  caption: string;
  className?: string | undefined;
  children: ReactNode;
}) {
  return (
    <div className={className === undefined ? styles.specimen : `${styles.specimen} ${className}`}>
      <span className={styles.caption}>{caption}</span>
      <div>{children}</div>
    </div>
  );
}

const PlusIcon = (
  <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
    <path d="M10 4v12M4 10h12" />
  </svg>
);

const MinusIcon = (
  <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
    <path d="M4 10h12" />
  </svg>
);

// ---------------------------------------------------------------------------------------
// Tokens
// ---------------------------------------------------------------------------------------

type ReadToken = (name: string) => string;

function Tokens({ read }: { read: ReadToken }) {
  return (
    <>
      <Section title="Colour tokens" note="The values shown are read from the page, for the theme chosen above.">
        {COLOUR_GROUPS.map((group) => (
          <div key={group.title} className={styles.specimen}>
            <h3 className={styles.groupTitle}>{group.title}</h3>
            <ul className={styles.swatches}>
              {group.names.map((name) => (
                <li key={name} className={styles.swatch}>
                  <span className={styles.chip} style={{ backgroundColor: `var(--color-${name})` }} />
                  <span className={styles.swatchText}>
                    <span>{`--color-${name}`}</span>
                    <span className={styles.swatchValue}>{read(`--color-${name}`)}</span>
                  </span>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </Section>

      <Section title="Type scale">
        <div className={styles.scale}>
          {FONT_SIZES.map((size) => (
            <ScaleRow key={size} name={`--font-size-${size}`} read={read} style={{ fontSize: `var(--font-size-${size})` }}>
              The quick brown fox jumps over the lazy dog
            </ScaleRow>
          ))}
          {FONT_FAMILIES.map((family) => (
            <ScaleRow
              key={family}
              name={`--font-${family}`}
              read={() => ""}
              style={{ fontFamily: `var(--font-${family})`, fontSize: "var(--font-size-lg)" }}
            >
              The quick brown fox 0123456789
            </ScaleRow>
          ))}
          {FONT_WEIGHTS.map((weight) => (
            <ScaleRow
              key={weight}
              name={`--font-weight-${weight}`}
              read={read}
              style={{ fontWeight: `var(--font-weight-${weight})` }}
            >
              The quick brown fox jumps over the lazy dog
            </ScaleRow>
          ))}
        </div>
      </Section>

      <Section title="Spacing and radii">
        <div className={styles.scale}>
          {SPACES.map((space) => (
            <ScaleRow key={space} name={`--space-${space}`} read={read}>
              <div className={styles.spaceBar} style={{ width: `var(--space-${space})` }} />
            </ScaleRow>
          ))}
        </div>
        <div className={styles.row}>
          {RADII.map((radius) => (
            <Specimen key={radius} caption={`--radius-${radius}`}>
              <div className={styles.radiusBox} style={{ borderRadius: `var(--radius-${radius})` }} />
            </Specimen>
          ))}
        </div>
      </Section>
    </>
  );
}

function ScaleRow({
  name,
  read,
  style,
  children,
}: {
  name: string;
  read: ReadToken;
  style?: CSSProperties;
  children: ReactNode;
}) {
  return (
    <>
      <span className={styles.scaleName}>{name}</span>
      <span className={styles.scaleValue}>{read(name)}</span>
      <div style={style}>{children}</div>
    </>
  );
}

// ---------------------------------------------------------------------------------------
// Components
// ---------------------------------------------------------------------------------------

function Buttons() {
  const [clicks, setClicks] = useState(0);
  const count = (): void => setClicks((n) => n + 1);
  return (
    <Section title="Button" note={`Activated ${clicks} times. Busy and unavailable buttons take focus and ignore activation.`}>
      {(["primary", "outline", "secondary", "pill"] as const).map((variant) => (
        <div key={variant} className={styles.row}>
          <Specimen caption={`${variant}`}>
            <Button variant={variant} onClick={count}>
              Do the thing
            </Button>
          </Specimen>
          <Specimen caption={`${variant}, busy`}>
            <Button variant={variant} busy onClick={count}>
              Working
            </Button>
          </Specimen>
          <Specimen caption={`${variant}, unavailable with a reason`}>
            <Button variant={variant} disabledReason="Choose an option first." onClick={count}>
              Do the thing
            </Button>
          </Specimen>
          <Specimen caption={`${variant}, native disabled`}>
            <Button variant={variant} disabled onClick={count}>
              Do the thing
            </Button>
          </Specimen>
        </div>
      ))}
      <div className={styles.row}>
        <Specimen caption="icon only">
          <Button iconOnly aria-label="Smaller" onClick={count}>
            {MinusIcon}
          </Button>
        </Specimen>
        <Specimen caption="icon only">
          <Button iconOnly aria-label="Larger" onClick={count}>
            {PlusIcon}
          </Button>
        </Specimen>
        <Specimen caption="icon only, unavailable, the reason out of sight">
          <Button iconOnly aria-label="Larger" disabledReason="As large as it goes." reasonHidden onClick={count}>
            {PlusIcon}
          </Button>
        </Specimen>
        <Specimen caption="icon only, busy">
          <Button iconOnly busy aria-label="Larger, working">
            {PlusIcon}
          </Button>
        </Specimen>
        <Specimen caption="icon only, native disabled">
          <Button iconOnly disabled aria-label="Larger, unavailable">
            {PlusIcon}
          </Button>
        </Specimen>
        <Specimen caption="icon beside the label">
          <Button onClick={count}>
            {PlusIcon}
            Add one
          </Button>
        </Specimen>
      </div>
      <div className={styles.row}>
        <Specimen caption="primary, full width of a step body" className={styles.column}>
          <Button variant="primary" className={styles.wide} onClick={count}>
            Start
          </Button>
        </Specimen>
        <Specimen caption="outline, full width of a step body" className={styles.column}>
          <Button variant="outline" className={styles.wide} onClick={count}>
            Cancel
          </Button>
        </Specimen>
      </div>
    </Section>
  );
}

function Switches() {
  const [first, setFirst] = useState(false);
  const [second, setSecond] = useState(true);
  const [third, setThird] = useState(true);
  const [fourth, setFourth] = useState(true);
  return (
    <Section title="Switch">
      <div className={styles.row}>
        <Specimen caption="off">
          <Switch checked={first} onChange={setFirst} label="Layer one" />
        </Specimen>
        <Specimen caption="on">
          <Switch checked={second} onChange={setSecond} label="Layer two" />
        </Specimen>
        <Specimen caption="label hidden">
          <Switch checked={third} onChange={setThird} label="Layer three" labelHidden />
        </Specimen>
        <Specimen caption="label hidden, with a picture">
          <Switch
            checked={fourth}
            onChange={setFourth}
            label="Night colours"
            labelHidden
            icon={
              <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round">
                <path d={fourth ? "M16.5 12.2A7 7 0 0 1 7.8 3.5a7 7 0 1 0 8.7 8.7z" : "M10 4a6 6 0 1 0 0 12 6 6 0 0 0 0-12z"} />
              </svg>
            }
          />
        </Specimen>
        <Specimen caption="unavailable, off">
          <Switch checked={false} onChange={noop} label="Layer four" disabled disabledReason="Nothing to show yet." />
        </Specimen>
        <Specimen caption="unavailable, on">
          <Switch checked onChange={noop} label="Layer five" disabled disabledReason="Fixed while work runs." />
        </Specimen>
      </div>
    </Section>
  );
}

function Checkboxes() {
  const [first, setFirst] = useState(false);
  const [second, setSecond] = useState(true);
  const [third, setThird] = useState(true);
  return (
    <Section title="Checkbox">
      <div className={styles.row}>
        <Specimen caption="unchecked">
          <Checkbox checked={first} onChange={setFirst} label="Include the details" />
        </Specimen>
        <Specimen caption="checked">
          <Checkbox checked={second} onChange={setSecond} label="Include the details" />
        </Specimen>
        <Specimen caption="with a description">
          <Checkbox
            checked={third}
            onChange={setThird}
            label="Include the details"
            description="Each detail is listed on its own line."
          />
        </Specimen>
        <Specimen caption="unavailable, unchecked">
          <Checkbox
            checked={false}
            onChange={noop}
            label="Include the details"
            disabled
            disabledReason="Fixed while work runs."
          />
        </Specimen>
        <Specimen caption="unavailable, checked">
          <Checkbox checked onChange={noop} label="Include the details" disabled disabledReason="Fixed while work runs." />
        </Specimen>
      </div>
    </Section>
  );
}

function NumberFields() {
  const [empty, setEmpty] = useState("");
  const [filled, setFilled] = useState("12");
  const [refused, setRefused] = useState("2.5");
  return (
    <Section title="NumberField" note="The field holds text; the caller decides what is refused.">
      <div className={styles.row}>
        <Specimen caption="empty">
          <NumberField label="Columns" value={empty} onChange={setEmpty} />
        </Specimen>
        <Specimen caption="with a value and a hint">
          <NumberField label="Columns" value={filled} onChange={setFilled} hint="A whole number." />
        </Specimen>
        <Specimen caption="refused">
          <NumberField
            label="Columns"
            value={refused}
            onChange={setRefused}
            hint="A whole number."
            error="Enter a whole number in the allowed range."
          />
        </Specimen>
        <Specimen caption="unavailable">
          <NumberField label="Columns" value="12" onChange={noop} disabled disabledReason="Fixed while work runs." />
        </Specimen>
      </div>
    </Section>
  );
}

const RADIO_GROUPS = [
  {
    id: "one",
    legend: "Group one",
    options: [
      { value: "a", label: "Option A", description: "Quick" },
      { value: "b", label: "Option B", description: "Even", trailing: <Badge tone="accent">Last used</Badge> },
      { value: "c", label: "Option C", description: "Careful" },
    ],
  },
  {
    id: "two",
    legend: "Group two",
    options: [
      { value: "d", label: "Option D" },
      { value: "e", label: "Option E with a longer name that wraps", trailing: <Badge tone="neutral">New</Badge> },
    ],
  },
  {
    id: "three",
    legend: "Group three",
    disabledReason: "not set up",
    options: [
      { value: "f", label: "Option F", description: "Quick" },
      { value: "g", label: "Option G" },
    ],
  },
];

function RadioGroups() {
  const [free, setFree] = useState<string | null>("b");
  const [none, setNone] = useState<string | null>(null);
  return (
    <Section title="RadioGroup" note="One Tab stop; the arrow keys move and select across the groups.">
      <div className={styles.row}>
        <Specimen caption="one selected; a group that cannot be selected" className={styles.column}>
          <RadioGroup name="gallery-free" label="Options" groups={RADIO_GROUPS} value={free} onChange={setFree} />
        </Specimen>
        <Specimen caption="none selected" className={styles.column}>
          <RadioGroup
            name="gallery-none"
            label="Options, none selected"
            groups={RADIO_GROUPS.slice(0, 1)}
            value={none}
            onChange={setNone}
          />
        </Specimen>
        <Specimen caption="locked, with the reason" className={styles.column}>
          <RadioGroup
            name="gallery-locked"
            label="Options, locked"
            groups={RADIO_GROUPS.slice(0, 2)}
            value="b"
            onChange={noop}
            locked
            lockedReason="Fixed while work runs."
          />
        </Specimen>
      </div>
    </Section>
  );
}

function AccordionSteps() {
  const [open, setOpen] = useState<number | null>(2);
  const toggle = (step: number) => (): void => setOpen((current) => (current === step ? null : step));
  return (
    <Section title="AccordionStep" note="Enter or Space on a header opens and closes it. The caller keeps one open at a time.">
      <div className={styles.panel}>
        <AccordionStep number={1} title="First step" summary="sample-file" state="done" open={open === 1} onToggle={toggle(1)}>
          <p>The body of a finished step.</p>
          <Button>Change it</Button>
        </AccordionStep>
        <AccordionStep number={2} title="Second step" summary="12 × 8" state="current" open={open === 2} onToggle={toggle(2)}>
          <p>The body of the current step, indented to the title.</p>
          <Button variant="primary">Confirm</Button>
        </AccordionStep>
        <AccordionStep
          number={3}
          title="Third step"
          summary="A long summary that is cut short at the edge of the panel"
          state="not_reached"
          open={open === 3}
          onToggle={toggle(3)}
        >
          <p>The body of a step not reached yet.</p>
        </AccordionStep>
        <AccordionStep
          number={4}
          title="Fourth step"
          summary="Not ready"
          state="unavailable"
          unavailableReason="Finish the third step first."
          open={false}
          onToggle={noop}
        >
          <p>Never shown.</p>
        </AccordionStep>
      </div>
    </Section>
  );
}

const TONES = ["neutral", "success", "info", "warning", "error", "accent"] as const;

function Badges() {
  return (
    <Section title="Badge">
      <div className={styles.row}>
        {TONES.map((tone) => (
          <Specimen key={tone} caption={tone}>
            <Badge tone={tone}>Sample label</Badge>
          </Specimen>
        ))}
      </div>
      <div className={styles.row}>
        {TONES.map((tone) => (
          <Specimen key={tone} caption={`${tone}, with its mark`}>
            <Badge tone={tone} icon>
              Sample label
            </Badge>
          </Specimen>
        ))}
      </div>
    </Section>
  );
}

function Messages() {
  return (
    <Section title="Message">
      <Message tone="info" title="Something to know">
        The explanation, in plain language, of what happened and what it means.
      </Message>
      <Message tone="warning" title="Something is incomplete">
        The result holds what arrived before the work stopped.
      </Message>
      <Message tone="error" title="Something failed" action={<Button>Try again</Button>}>
        The explanation of the failure, with one control that recovers in place.
      </Message>
    </Section>
  );
}

function StatusIndicators() {
  return (
    <Section title="StatusIndicator">
      <div className={styles.bar}>
        <Badge tone="accent">Simulated</Badge>
        <StatusIndicator name="Service one" ok okText="key set" notOkText="no key" />
        <StatusIndicator name="Service two" ok={false} okText="key set" notOkText="no key" />
      </div>
      <div className={styles.bar}>
        <StatusIndicator name="Service one" ok compact okText="key set" notOkText="no key" />
        <StatusIndicator name="Service two" ok={false} compact okText="key set" notOkText="no key" />
      </div>
    </Section>
  );
}

function Progresses() {
  return (
    <Section title="Progress" note="Motion stops when the system asks for reduced motion; the shapes stay.">
      <div className={styles.status}>
        <div className={styles.stack}>
          <Progress label="Determinate, at rest" value={0.4} />
          <Progress label="Determinate, active" value={0.6} active />
          <Progress label="Complete" value={1} />
          <Progress label="Nothing yet" value={0} />
          <Progress label="Indeterminate" />
          <Progress label="Indeterminate, at rest" active={false} />
          <span className={styles.caption}>label hidden</span>
          <Progress label="Hidden label" labelHidden value={0.25} />
        </div>
      </div>
    </Section>
  );
}

function Dialogs() {
  const [open, setOpen] = useState(false);
  const [answer, setAnswer] = useState("No answer yet.");
  return (
    <Section title="ConfirmDialog" note="Focus starts on the answer that loses nothing; Escape cancels; focus returns to the opener.">
      <div className={styles.row}>
        <Button onClick={() => setOpen(true)}>Open the dialog</Button>
        <p aria-live="polite">{answer}</p>
      </div>
      <ConfirmDialog
        open={open}
        title="Replace what is here?"
        confirmLabel="Replace"
        cancelLabel="Keep it"
        onConfirm={() => {
          setOpen(false);
          setAnswer("Confirmed.");
        }}
        onCancel={() => {
          setOpen(false);
          setAnswer("Cancelled.");
        }}
      >
        The result has not been saved. Replacing it discards the work done so far.
      </ConfirmDialog>
    </Section>
  );
}

function FeedLines() {
  return (
    <Section title="FeedLine">
      <div className={styles.status}>
        <ul className={styles.feed}>
          <FeedLine kind="reasoning" label="Thinking">
            Three rooms joined by two corridors; working in cell coordinates.
          </FeedLine>
          <FeedLine kind="tool_call_succeeded" label="Tool">
            measure_region(whole area) → loaded
          </FeedLine>
          <FeedLine kind="tool_call_failed" label="Tool" failedText="failed">
            place_items(20 items) → out of range
          </FeedLine>
          <FeedLine kind="item_ignored" label="Ignored">
            An item outside the grid was left out.
          </FeedLine>
          <FeedLine kind="change" label="Changed">
            Reviewer removed 2 items: the edges of a table, not walls.
          </FeedLine>
          <FeedLine kind="reasoning" label="Thinking">
            A long line of reasoning that runs past the width of the feed and wraps onto a second line, to show that the
            label column stays where it is.
          </FeedLine>
        </ul>
      </div>
    </Section>
  );
}

function Legends() {
  return (
    <Section
      title="Legend and map marks"
      note="The marks are told apart by shape; the map draws the same ones. An item that can still change keeps its shape and colour and has a broken or dotted line, or a hollow marker."
    >
      <Legend
        wallLabel="Walls"
        portalLabel="Portals"
        lightLabel="Light sources"
        provisionalLabel="Can still change"
      />
      <svg className={styles.map} viewBox="0 0 300 80" role="img" aria-label="The three marks as the map draws them">
        <WallMark a={{ x: 20, y: 20 }} b={{ x: 120, y: 20 }} />
        <WallMark a={{ x: 120, y: 20 }} b={{ x: 120, y: 60 }} />
        <PortalMark a={{ x: 150, y: 40 }} b={{ x: 210, y: 40 }} barLength={12} />
        <PortalMark a={{ x: 235, y: 15 }} b={{ x: 235, y: 65 }} barLength={12} />
        <LightMark position={{ x: 270, y: 40 }} size={12} />
      </svg>
      <svg
        className={styles.map}
        viewBox="0 0 300 80"
        role="img"
        aria-label="The three marks as the map draws an item that can still change"
      >
        <WallMark a={{ x: 20, y: 20 }} b={{ x: 120, y: 20 }} state="provisional" />
        <WallMark a={{ x: 120, y: 20 }} b={{ x: 120, y: 60 }} state="provisional" />
        <PortalMark a={{ x: 150, y: 40 }} b={{ x: 210, y: 40 }} barLength={12} state="provisional" />
        <PortalMark a={{ x: 235, y: 15 }} b={{ x: 235, y: 65 }} barLength={12} state="provisional" />
        <LightMark position={{ x: 270, y: 40 }} size={12} state="provisional" />
      </svg>
    </Section>
  );
}

// ---------------------------------------------------------------------------------------

export function Gallery() {
  const [theme, setTheme] = useState<Theme>("dark");

  // The attribute is set where the theme changes, before the render that reads the tokens.
  const switchTheme = (): void => {
    const next: Theme = theme === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    setTheme(next);
  };
  const computed = getComputedStyle(document.documentElement);
  const read: ReadToken = (name) => computed.getPropertyValue(name).trim();

  return (
    <main className={styles.page}>
      <header className={styles.top}>
        <div>
          <h1>Design system</h1>
          <p className={styles.intro}>Every token and every shared component, in every state. Theme: {theme}.</p>
        </div>
        <Button aria-pressed={theme === "light"} onClick={switchTheme}>
          {theme === "dark" ? "Light mode" : "Dark mode"}
        </Button>
      </header>
      <Tokens read={read} />
      <Buttons />
      <Switches />
      <Checkboxes />
      <NumberFields />
      <RadioGroups />
      <AccordionSteps />
      <Badges />
      <Messages />
      <StatusIndicators />
      <Progresses />
      <Dialogs />
      <FeedLines />
      <Legends />
    </main>
  );
}
