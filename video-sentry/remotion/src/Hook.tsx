import {
  AbsoluteFill,
  Easing,
  Img,
  OffthreadVideo,
  Sequence,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";

export type Shot = {
  seconds: number;
  image?: string;
  clip?: string;
  from?: number;
  push?: number;
  headline?: string;
  readout?: string;
  box?: [number, number, number, number];
  focus?: [number, number];
  title?: string;
  subtitle?: string;
  natural?: [number, number];
};

export type HookProps = {
  shots: Shot[];
  size?: [number, number, number];
  box_color?: string;
  box_pad?: number;
};

const SANS = '"Helvetica Neue", Helvetica, Arial, sans-serif';
const MONO = 'Menlo, "SF Mono", Monaco, monospace';

const src = (p: string) => (/^https?:\/\//.test(p) ? p : staticFile(p));

const enter = (frame: number, fps: number, delay = 0) =>
  interpolate(frame, [delay * fps, (delay + 0.35) * fps], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.out(Easing.cubic),
  });

const Box = ({ shot, color, pad }: { shot: Shot; color: string; pad: number }) => {
  const frame = useCurrentFrame();
  const { width, height, fps } = useVideoConfig();
  if (!shot.box || !shot.natural) return null;
  const [nw, nh] = shot.natural;
  const scale = Math.max(width / nw, height / nh);
  const offX = (nw * scale - width) / 2;
  const offY = (nh * scale - height) / 2;
  const [bx, by, bw, bh] = shot.box;
  const w = bw * scale + 2 * pad;
  const h = bh * scale + 2 * pad;
  const drawn = enter(frame, fps, shot.push ? shot.seconds * 0.55 : 0.4);
  const perimeter = 2 * (w + h);
  return (
    <svg style={{ position: "absolute", inset: 0 }} width={width} height={height}>
      <rect
        x={bx * scale - offX - pad}
        y={by * scale - offY - pad}
        width={w}
        height={h}
        fill="none"
        stroke={color}
        strokeOpacity={0.95}
        strokeWidth={4}
        strokeDasharray={perimeter}
        strokeDashoffset={perimeter * (1 - drawn)}
      />
    </svg>
  );
};

const Picture = ({ shot, color, pad }: { shot: Shot; color: string; pad: number }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const frames = Math.round(shot.seconds * fps);
  const zoom = shot.push
    ? interpolate(frame, [0, frames], [1, 1 + shot.push], {
        extrapolateRight: "clamp",
        easing: Easing.out(Easing.quad),
      })
    : 1;
  const fill = { width: "100%", height: "100%", objectFit: "cover" as const };
  const { width, height } = useVideoConfig();
  const target = shot.focus ?? (shot.box ? [shot.box[0] + shot.box[2] / 2, shot.box[1] + shot.box[3] / 2] : null);
  let origin = "50% 50%";
  if (target && shot.natural) {
    const [nw, nh] = shot.natural;
    const s = Math.max(width / nw, height / nh);
    origin = `${((target[0] * s - (nw * s - width) / 2) / width) * 100}% ${((target[1] * s - (nh * s - height) / 2) / height) * 100}%`;
  }
  return (
    <AbsoluteFill style={{ transform: `scale(${zoom})`, transformOrigin: origin }}>
      {shot.image && <Img src={src(shot.image)} style={fill} />}
      {shot.clip && (
        <OffthreadVideo
          src={src(shot.clip)}
          startFrom={Math.round((shot.from ?? 0) * fps)}
          muted
          style={fill}
        />
      )}
      <Box shot={shot} color={color} pad={pad} />
    </AbsoluteFill>
  );
};

const Lower = ({ shot }: { shot: Shot }) => {
  const frame = useCurrentFrame();
  const { width, height, fps } = useVideoConfig();
  const left = width * 0.0625;
  const head = enter(frame, fps, 0.1);
  const read = enter(frame, fps, 0.4);
  return (
    <>
      {shot.headline && (
        <div
          style={{
            position: "absolute",
            left,
            top: height - height * 0.241,
            fontFamily: SANS,
            fontWeight: 600,
            fontSize: height * 0.089,
            color: "white",
            background: "rgba(0,0,0,0.55)",
            padding: "6px 28px",
            opacity: head,
            transform: `translateY(${(1 - head) * 24}px)`,
          }}
        >
          {shot.headline}
        </div>
      )}
      {shot.readout && (
        <div
          style={{
            position: "absolute",
            left,
            top: height - height * 0.213,
            fontFamily: MONO,
            fontSize: height * 0.041,
            whiteSpace: "pre",
            color: "white",
            background: "rgba(0,0,0,0.65)",
            padding: "14px 26px",
            opacity: read,
            transform: `translateY(${(1 - read) * 16}px)`,
          }}
        >
          {shot.readout}
        </div>
      )}
    </>
  );
};

const Plate = ({ shot }: { shot: Shot }) => {
  const frame = useCurrentFrame();
  const { height, fps } = useVideoConfig();
  const pop = spring({ frame, fps, config: { damping: 200 } });
  const sub = enter(frame, fps, 0.5);
  return (
    <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", color: "white" }}>
      <div
        style={{
          fontFamily: SANS,
          fontWeight: 700,
          fontSize: height * 0.13,
          opacity: pop,
          transform: `scale(${0.92 + 0.08 * pop})`,
        }}
      >
        {shot.title}
      </div>
      {shot.subtitle && (
        <div
          style={{
            fontFamily: MONO,
            fontSize: height * 0.043,
            marginTop: height * 0.03,
            opacity: sub,
          }}
        >
          {shot.subtitle}
        </div>
      )}
    </AbsoluteFill>
  );
};

export const Hook = ({ shots, box_color = "#ff3b30", box_pad = 14 }: HookProps) => {
  const { fps } = useVideoConfig();
  let at = 0;
  return (
    <AbsoluteFill style={{ backgroundColor: "black" }}>
      {shots.map((shot, i) => {
        const frames = Math.round(shot.seconds * fps);
        const from = at;
        at += frames;
        return (
          <Sequence key={i} from={from} durationInFrames={frames}>
            <AbsoluteFill style={{ overflow: "hidden" }}>
              {(shot.image || shot.clip) && <Picture shot={shot} color={box_color} pad={box_pad} />}
              <Lower shot={shot} />
              {shot.title && <Plate shot={shot} />}
            </AbsoluteFill>
          </Sequence>
        );
      })}
    </AbsoluteFill>
  );
};
