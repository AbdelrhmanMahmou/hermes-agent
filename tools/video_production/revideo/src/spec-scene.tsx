import {all, createRef, easeOutCubic, makeProject, waitFor} from '@revideo/core';
import {Audio, Circle, Layout, Line, Rect, Txt, makeScene2D} from '@revideo/2d';
import spec from './spec.json';

// One template, driven entirely by spec.json: a new video is a new spec, never new code.
// Everything Chromium can do with text comes for free here, Arabic shaping included.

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
const CARD = '#0c0e12';
const FONT = 'Noto Sans Arabic, DejaVu Sans, sans-serif';

function sceneFor(entry: SceneSpec, index: number) {
  return makeScene2D(`scene-${index}`, function* (view) {
    const card = createRef<Rect>();
    const title = createRef<Txt>();
    const rule = createRef<Rect>();
    const elements = entry.elements ?? [];
    const bars = elements.find(e => e.kind === 'bars');
    const counter = elements.find(e => e.kind === 'counter');
    const icons = elements.find(e => e.kind === 'icons');
    const mockup = elements.find(e => e.kind === 'mockup');
    const pointer = elements.find(e => e.kind === 'arrow');

    const barRefs = (bars?.values ?? []).map(() => createRef<Rect>());
    const barLabels = (bars?.values ?? []).map(() => createRef<Txt>());
    const iconRows = (icons?.labels ?? []).map(() => createRef<Txt>());
    const iconDots = (icons?.labels ?? []).map(() => createRef<Circle>());
    const counterRef = createRef<Txt>();
    const mockRef = createRef<Rect>();
    const mockInner = createRef<Rect>();
    const pointerRef = createRef<Line>();
    const pointerHead = createRef<Line>();

    const cardY = index % 2 === 0 ? -H * 0.30 : -H * 0.34;
    const artY = H * 0.02;
    const artW = W * 0.80;
    const counterValue = counter?.number ?? 0;

    view.add(
      <Layout>
        {index === 0 && data.audio ? <Audio src={data.audio} /> : null}

        <Rect
          ref={card}
          width={W * 0.84}
          height={H * 0.20}
          radius={index % 2 === 0 ? 48 : 18}
          fill={CARD}
          stroke={ACCENT}
          lineWidth={3}
          y={cardY}
          scale={0.94}
          opacity={0}
        />
        <Txt
          ref={title}
          text={entry.text}
          fontSize={80}
          fill={INK}
          fontFamily={FONT}
          width={W * 0.72}
          textAlign={'right'}
          direction={'rtl'}
          y={cardY}
          opacity={0}
        />
        <Rect ref={rule} width={0} height={10} radius={5} fill={ACCENT} y={cardY + H * 0.085} />

        {bars?.values?.map((value, barIndex) => (
          <Rect
            ref={barRefs[barIndex]}
            width={artW * 0.13}
            height={0}
            radius={10}
            fill={ACCENT}
            x={-artW / 2 + artW * 0.16 * barIndex + artW * 0.08}
            y={artY + H * 0.16}
          />
        ))}
        {bars?.values?.map((value, barIndex) => (
          <Txt
            ref={barLabels[barIndex]}
            text={String(bars.labels?.[barIndex] ?? '')}
            fontSize={54}
            fill={INK}
            fontFamily={FONT}
            opacity={0}
            x={-artW / 2 + artW * 0.16 * barIndex + artW * 0.08}
            y={artY + H * 0.285}
          />
        ))}

        {icons?.labels?.map((label, rowIndex) => (
          <Layout>
            <Circle
              ref={iconDots[rowIndex]}
              width={64}
              height={64}
              fill={ACCENT}
              opacity={0}
              x={artW / 2 - 24}
              y={artY - H * 0.02 + rowIndex * H * 0.095}
            />
            <Txt
              ref={iconRows[rowIndex]}
              text={label}
              fontSize={62}
              fill={INK}
              fontFamily={FONT}
              textAlign={'right'}
              direction={'rtl'}
              width={artW - 110}
              opacity={0}
              x={0}
              y={artY - H * 0.02 + rowIndex * H * 0.095}
            />
          </Layout>
        ))}

        {mockup ? (
          <>
            <Rect
              ref={mockRef}
              width={W * 0.52}
              height={H * 0.26}
              radius={36}
              fill={'#101419'}
              stroke={ACCENT}
              lineWidth={4}
              y={artY + H * 0.02}
              opacity={0}
            />
            <Rect
              ref={mockInner}
              width={W * 0.40}
              height={0}
              radius={18}
              fill={ACCENT}
              y={artY + H * 0.12}
              opacity={0}
            />
          </>
        ) : null}

        {counter ? (
          <Txt
            ref={counterRef}
            text={'0'}
            fontSize={210}
            fill={ACCENT}
            fontFamily={FONT}
            opacity={0}
            y={artY}
          />
        ) : null}

        {pointer ? (
          <>
            <Line
              ref={pointerRef}
              points={[
                [-W * 0.26, artY + H * 0.14],
                [W * 0.02, artY - H * 0.02],
              ]}
              stroke={ACCENT}
              lineWidth={8}
              end={0}
            />
            <Line
              ref={pointerHead}
              points={[
                [W * 0.02, artY - H * 0.02],
                [-W * 0.03, artY - H * 0.01],
              ]}
              stroke={ACCENT}
              lineWidth={8}
              end={0}
            />
          </>
        ) : null}
      </Layout>,
    );

    const values = bars?.values ?? [];
    const peak = Math.max(...values, 1);
    const targets = () => [
      card().scale(1, 0.4, easeOutCubic),
      card().opacity(1, 0.35, easeOutCubic),
      title().opacity(1, 0.5, easeOutCubic),
      rule().width(W * 0.62, 0.5, easeOutCubic),
      ...barRefs.map((bar, barIndex) =>
        bar().height((H * 0.26 * (values[barIndex] ?? 0)) / peak, 0.5, easeOutCubic),
      ),
      ...barLabels.map(label => label().opacity(1, 0.3, easeOutCubic)),
      ...iconDots.map((dot, rowIndex) =>
        dot().opacity(1, 0.3, easeOutCubic).wait(rowIndex * 0.12),
      ),
      ...iconRows.map((row, rowIndex) => row().opacity(1, 0.3, easeOutCubic).wait(rowIndex * 0.12)),
      ...(mockup
        ? [mockRef().opacity(1, 0.4, easeOutCubic), mockInner().height(H * 0.16, 0.6, easeOutCubic)]
        : []),
      ...(counter
        ? [
            counterRef().opacity(1, 0.3, easeOutCubic),
            counterRef().text('0', 0).to(String(counterValue), entry.seconds * 0.6),
          ]
        : []),
      ...(pointer ? [pointerRef().end(1, 0.6, easeOutCubic), pointerHead().end(1, 0.25, easeOutCubic)] : []),
      // the scene's own length: all() waits for the longest thread, so this fixes the duration
      waitFor(Math.max(0.2, entry.seconds)),
    ];
    yield* all(...targets());
  });
}

export default makeProject({
  scenes: data.scenes.map((entry, index) => sceneFor(entry, index)),
  settings: {size: {x: W, y: H}, fps: data.fps ?? 30},
});
