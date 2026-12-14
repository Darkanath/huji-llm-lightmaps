import type { ReactNode } from "react";

import styles from "./Legend.module.css";
import { LightMark, PortalMark, WallMark } from "./marks";

/*
 * The legend of the map (FR-010): walls, portals and light sources, each as a small sample
 * of the map surface carrying the very mark the map draws, beside its name. A fourth entry
 * shows how an item looks while it can still change: a broken line and a hollow marker. The
 * samples are pictures only; the visible label is what names an entry. Nothing here can take
 * focus.
 */

export type LegendProps = {
  wallLabel: string;
  portalLabel: string;
  lightLabel: string;
  /** Names the look of an item that is placed and not yet accepted. */
  provisionalLabel: string;
};

function Entry({ label, children }: { label: string; children: ReactNode }) {
  return (
    <li className={styles.entry}>
      <span className={styles.sample}>
        {/* The box of the picture is the sample of tokens.css, one unit to a pixel. */}
        <svg className={styles.picture} viewBox="0 0 40 16" aria-hidden="true" focusable="false">
          {children}
        </svg>
      </span>
      <span className={styles.label}>{label}</span>
    </li>
  );
}

export function Legend({ wallLabel, portalLabel, lightLabel, provisionalLabel }: LegendProps) {
  return (
    <ul className={styles.legend}>
      <Entry label={wallLabel}>
        <WallMark a={{ x: 4, y: 8 }} b={{ x: 36, y: 8 }} />
      </Entry>
      <Entry label={portalLabel}>
        <PortalMark a={{ x: 6, y: 8 }} b={{ x: 34, y: 8 }} barLength={10} />
      </Entry>
      <Entry label={lightLabel}>
        <LightMark position={{ x: 20, y: 8 }} size={12} />
      </Entry>
      <Entry label={provisionalLabel}>
        <WallMark a={{ x: 3, y: 8 }} b={{ x: 23, y: 8 }} state="provisional" />
        <LightMark position={{ x: 32, y: 8 }} size={10} state="provisional" />
      </Entry>
    </ul>
  );
}
