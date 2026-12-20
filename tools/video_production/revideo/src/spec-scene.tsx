import {all, createRef, easeInOutCubic, easeOutCubic, makeProject, waitFor} from '@revideo/core';
import {Circle, Layout, Line, Rect, Txt, makeScene2D} from '@revideo/2d';
import spec from './spec.json';

// One template, driven by spec.json. Composition rules, learned by looking at the frames:
// fill the frame, give every scene one dominant element, keep the panel on screen so a scene
// change is a change of contents rather than a cut, and never leave a dead band at the edges.

type Element = {
  kind: string;
  at?: [number, number];
  size?: number;
  values?: number[];
  labels?: string[];
  number?: number;
  label?: string;
};
type SceneSpec = {text: string; seconds: number; variant?: number; elements?: Element[]};

const data = spec as unknown as {
  scenes: SceneSpec[];
  fps?: number;
  size?: {x: number; y: number};
  audio?: string;
};

const W = data.size?.x ?? 1080;
const H = data.size?.y ?? 1920;
const INK = '#f5f6f8';
const ACCENT = '#00d1b2';
const PANEL = '#0c0e12';
const FONT = 'Noto Sans Arabic, DejaVu Sans, sans-serif';

const PANEL_TOP = -H * 0.30;
const PANEL_H = H * 0.36;
const ART_Y = H * 0.12;
const ART_W = W * 0.86;


const FIGURE_INK = '#101418';

/** A flat character: head, body, arms, eyes, legs. Primitives, so every part animates on its
 *  own - it arrives, breathes, blinks, gestures at what is on screen, and leaves. */
function characterAt(x: number, y: number) {
  const root = createRef<Layout>();
  const eyes = createRef<Layout>();
  const armNear = createRef<Line>();
  return {
    root, eyes, armNear,
    node: (
      <Layout ref={root} x={x} y={y + 140} opacity={0}>
        <Rect width={132} height={176} radius={44} fill={ACCENT} y={40} />
        <Circle width={118} height={118} fill={ACCENT} y={-80} />
        <Layout ref={eyes} y={-88}>
          <Circle width={16} height={16} fill={FIGURE_INK} x={-26} />
          <Circle width={16} height={16} fill={FIGURE_INK} x={26} />
        </Layout>
        <Line points={[[-56, 10], [-108, 66]]} stroke={ACCENT} lineWidth={22} lineCap={'round'} />
        <Line ref={armNear} points={[[56, 10], [104, 60]]} stroke={ACCENT} lineWidth={22} lineCap={'round'} />
        <Rect width={40} height={64} radius={18} fill={ACCENT} x={-32} y={170} />
        <Rect width={40} height={64} radius={18} fill={ACCENT} x={32} y={170} />
      </Layout>
    ),
  };
}

function sceneFor(entry: SceneSpec, index: number) {
  return makeScene2D(`scene-${index}`, function* (view) {
    const title = createRef<Txt>();
    const rule = createRef<Rect>();
    const elements = entry.elements ?? [];
    const bars = elements.find(e => e.kind === 'bars');
    const counter = elements.find(e => e.kind === 'counter');
    const icons = elements.find(e => e.kind === 'icons');
    const mockup = elements.find(e => e.kind === 'mockup');
    const pointer = elements.find(e => e.kind === 'arrow');

    const values = bars?.values ?? [];
    const peak = Math.max(...values, 1);
    const barRefs = values.map(() => createRef<Rect>());
    const barLabels = values.map(() => createRef<Txt>());
    const rowRefs = (icons?.labels ?? []).map(() => createRef<Layout>());
    const counterRef = createRef<Txt>();
    const mockRef = createRef<Rect>();
    const mockInner = createRef<Rect>();
    const pointerRef = createRef<Line>();
    const pointerHead = createRef<Line>();
    const seconds = Math.max(0.4, entry.seconds);
    const side = index % 2 === 0 ? -W * 0.30 : W * 0.30;
    const figure = characterAt(side, H * 0.30);

    view.add(
      <Layout>

        {/* the panel is always on screen: the scene changes what is inside it, not the panel */}
        <Rect
          width={W * 0.94}
          height={PANEL_H}
          radius={44}
          fill={PANEL}
          stroke={ACCENT}
          lineWidth={4}
          y={PANEL_TOP}
        />
        <Txt
          ref={title}
          text={entry.text}
          fontSize={104}
          fill={INK}
          fontFamily={FONT}
          width={W * 0.84}
          textAlign={'right'}
          direction={'rtl'}
          y={PANEL_TOP}
          x={W * 0.06}
          opacity={0}
        />
        <Rect ref={rule} width={0} height={12} radius={6} fill={ACCENT} y={PANEL_TOP + PANEL_H / 2 - 26} />

        {values.map((value, barIndex) => (
          <Rect
            ref={barRefs[barIndex]}
            width={ART_W * 0.14}
            height={0}
            radius={12}
            fill={ACCENT}
            x={-ART_W / 2 + ART_W * 0.17 * barIndex + ART_W * 0.085}
            y={ART_Y + H * 0.20}
          />
        ))}
        {values.map((value, barIndex) => (
          <Txt
            ref={barLabels[barIndex]}
            text={String(bars?.labels?.[barIndex] ?? '')}
            fontSize={64}
            fill={INK}
            fontFamily={FONT}
            opacity={0}
            x={-ART_W / 2 + ART_W * 0.17 * barIndex + ART_W * 0.085}
            y={ART_Y + H * 0.33}
          />
        ))}

        {/* icon rows: a real glyph (a rounded chip with a tick), not a bullet */}
        {(icons?.labels ?? []).map((label, rowIndex) => (
          <Layout ref={rowRefs[rowIndex]} opacity={0} y={ART_Y - H * 0.06 + rowIndex * H * 0.115}>
            <Rect
              width={84}
              height={84}
              radius={20}
              stroke={ACCENT}
              lineWidth={4}
              fill={'#101418'}
              x={ART_W / 2 - 52}
            />
            <Line points={[[ART_W / 2 - 78, 0], [ART_W / 2 - 56, 22], [ART_W / 2 - 26, -22]]}
                  stroke={ACCENT} lineWidth={8} />
            <Txt
              text={label}
              fontSize={72}
              fill={INK}
              fontFamily={FONT}
              textAlign={'right'}
              direction={'rtl'}
              width={ART_W - 150}
              x={-60}
            />
          </Layout>
        ))}

        {mockup ? (
          <>
            <Rect
              ref={mockRef}
              width={W * 0.62}
              height={H * 0.34}
              radius={40}
              fill={'#101419'}
              stroke={ACCENT}
              lineWidth={5}
              y={ART_Y}
              opacity={0}
            />
            <Rect
              ref={mockInner}
              width={W * 0.50}
              height={0}
              radius={20}
              fill={ACCENT}
              y={ART_Y + H * 0.09}
              opacity={0}
            />
          </>
        ) : null}

        {figure.node}

        {counter ? (
          <Txt
            ref={counterRef}
            text={'0'}
            fontSize={260}
            fill={ACCENT}
            fontFamily={FONT}
            opacity={0}
            y={ART_Y}
          />
        ) : null}

        {pointer ? (
          <>
            <Line
              ref={pointerRef}
              points={[[-W * 0.34, ART_Y + H * 0.18], [W * 0.10, ART_Y - H * 0.10]]}
              stroke={ACCENT}
              lineWidth={10}
              end={0}
            />
            <Line
              ref={pointerHead}
              points={[[W * 0.10, ART_Y - H * 0.10], [W * 0.02, ART_Y - H * 0.08]]}
              stroke={ACCENT}
              lineWidth={10}
              end={0}
            />
          </>
        ) : null}
      </Layout>,
    );

    // One all() that also waits out the scene, so the length is exactly the spec's.
    yield* all(
      title().opacity(1, 0.45, easeOutCubic),
      title().x(0, 0.5, easeOutCubic),
      rule().width(W * 0.86, 0.55, easeOutCubic),
      ...barRefs.map((bar, barIndex) =>
        bar().height((H * 0.34 * (values[barIndex] ?? 0)) / peak, 0.6, easeOutCubic),
      ),
      ...barLabels.map((label, barIndex) =>
        label().opacity(1, 0.3, easeOutCubic).wait(0.25 + barIndex * 0.08),
      ),
      ...rowRefs.map((row, rowIndex) => row().opacity(1, 0.4, easeOutCubic).wait(rowIndex * 0.14)),
      ...(mockup
        ? [mockRef().opacity(1, 0.4, easeOutCubic), mockInner().height(H * 0.20, 0.7, easeOutCubic)]
        : []),
      ...(counter
        ? [
            counterRef().opacity(1, 0.3, easeOutCubic),
            counterRef().text('0', 0).to(String(counter.number ?? 0), seconds * 0.55),
          ]
        : []),
      ...(pointer
        ? [pointerRef().end(1, 0.7, easeOutCubic), pointerHead().end(1, 0.3, easeOutCubic)]
        : []),
      // the text leaves before the scene does, so the next one arrives into a moving frame
      title().opacity(0, 0.3, easeInOutCubic).wait(seconds - 0.35),
      // the character: arrives with an ease, breathes, blinks, gestures, leaves with the scene
      figure.root().opacity(1, 0.5, easeOutCubic),
      figure.root().y(H * 0.30, 0.7, easeOutCubic),
      figure.root().scale(1.25, 0.6, easeOutCubic).to(1.31, seconds * 0.5, easeInOutCubic),
      ...Array.from({ length: Math.max(1, Math.floor(seconds / 2.4)) }, (_, blinkIndex) => [
        figure.eyes().scale.y(0.12, 0.06).wait(2.2 + blinkIndex * 2.4),
        figure.eyes().scale.y(1, 0.08).wait(2.3 + blinkIndex * 2.4),
      ]).flat(),
      figure.armNear().rotation(-26, 0.6, easeOutCubic).wait(0.9),
      figure.armNear().rotation(0, 0.7, easeInOutCubic).wait(1.7),
      waitFor(seconds),
    );
  });
}

export default makeProject({
  scenes: data.scenes.map((entry, index) => sceneFor(entry, index)),
  settings: {size: {x: W, y: H}, fps: data.fps ?? 30},
});
