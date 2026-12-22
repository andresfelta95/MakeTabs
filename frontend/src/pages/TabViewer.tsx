import { useMemo, useState, type ReactNode } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { EmptyState, Icon, IconButton, LinkButton, Menu, Tag, Title, useToast } from "pixelkit";
import ChordSheet from "../components/ChordSheet";
import Cover from "../components/Cover";
import Layout, { Loading } from "../components/Layout";
import SourceNote from "../components/SourceNote";
import TabProgress from "../components/TabProgress";
import TabStage from "../components/TabStage";
import { useSignInPrompt } from "../components/SignInPrompt";
import { generateTabs } from "../api/spotify";
import { errorStatus } from "../api/client";
import { useAuth } from "../hooks/useAuth";
import { useTabJob } from "../hooks/useSpotify";
import { fileName, saveFile } from "../lib/download";
import { renderWav } from "../lib/synth";
import { buildTabText } from "../lib/tabText";
import { buildTimeline, tuningName } from "../lib/timeline";
import type { TabData, TabJob, Track } from "../types";

/** `/tab/:jobId`: a tab to play along with, or the wait for it. */
export default function TabViewer() {
  const { jobId } = useParams<{ jobId: string }>();
  const { data: job, isError } = useTabJob(jobId ?? null);
  const { user } = useAuth();
  const { again, starting } = useMakeAgain(job);

  if (isError && !job) {
    return (
      <Layout title="Not found">
        <div role="alert">
          <h1 className="pk-sr">Not found</h1>
          <EmptyState
            art={<Icon name="guitar" scale={2} />}
            title="Couldn't find that one"
            action={
              <LinkButton kind="primary" icon="library" href="/tabs">
                Browse the library
              </LinkButton>
            }
          >
            It may have been removed, or the link is wrong.
          </EmptyState>
        </div>
      </Layout>
    );
  }
  if (!job) {
    return (
      <Layout>
        <Loading label="Loading the tab" />
      </Layout>
    );
  }

  const title = job.track?.title ?? "Guitar tab";
  if (job.status !== "done") {
    return (
      <Layout title={title}>
        <SongHead track={job.track} />
        <TabProgress job={job} signedIn={!!user} retrying={starting} onRetry={again} />
      </Layout>
    );
  }
  if (!job.has_guitar || !job.tab_data) {
    return (
      <Layout title={title}>
        <SongHead track={job.track} />
        <EmptyState
          art={<Icon name="guitar" scale={2} />}
          title="No guitar detected"
          action={
            <LinkButton kind="primary" icon="search" href="/">
              Search another song
            </LinkButton>
          }
        >
          MakeTabs listened to this song and found no guitar in it. Try a different one.
        </EmptyState>
      </Layout>
    );
  }
  return (
    <Layout title={title}>
      <FinishedTab key={job.job_id} job={job} tab={job.tab_data} again={again} starting={starting} />
    </Layout>
  );
}

interface FinishedTabProps {
  job: TabJob;
  tab: TabData;
  again: () => void;
  starting: boolean;
}

function FinishedTab({ job, tab, again, starting }: FinishedTabProps) {
  const song = useMemo(() => buildTimeline(tab), [tab]);
  const toast = useToast();
  const [rendering, setRendering] = useState(false);
  const { title, artist } = job.track ?? {};

  const saveText = () =>
    saveFile(new Blob([buildTabText(tab, title, artist)], { type: "text/plain" }), `${fileName(title)}_tab.txt`);

  const saveSound = async () => {
    setRendering(true);
    toast("Making the sound file. This takes a moment.");
    try {
      saveFile(await renderWav(song), `${fileName(title)}_synth.wav`);
    } catch {
      toast("The sound file could not be made.", { tone: "error" });
    } finally {
      setRendering(false);
    }
  };

  const note = <SourceNote source={job.source} info={tab.source_info} />;
  return (
    <>
      <SongHead track={job.track} tuning={tab.tuning} source={job.source}>
        <Menu
          label="Download"
          icon="download"
          showLabel
          align="end"
          items={[
            { id: "txt", label: "The tab as text", hint: ".txt", onSelect: saveText },
            {
              id: "wav",
              label: "The sound of the tab",
              hint: ".wav",
              disabled: rendering || !song.sounds.length,
              onSelect: () => void saveSound(),
            },
          ]}
        />
        <IconButton kind="plain" icon="restore" label="Make this tab again" busy={starting} onClick={again} />
      </SongHead>
      {song.parts.length > 0 ? (
        <TabStage tab={tab} song={song} jobId={job.job_id} source={job.source}>
          {note}
        </TabStage>
      ) : (
        note
      )}
      {tab.chord_sheet && <ChordSheet sections={tab.chord_sheet} sourceUrl={tab.source_info?.url} />}
    </>
  );
}

interface SongHeadProps {
  track: Track | null;
  tuning?: string[];
  source?: string | null;
  children?: ReactNode;
}

function SongHead({ track, tuning, source, children }: SongHeadProps) {
  const navigate = useNavigate();
  const { key } = useLocation();
  const title = track?.title ?? "Unknown song";
  return (
    <div className="song-head">
      {/* Opened from a link: there is nothing to go back to. */}
      <IconButton icon="arrow-left" label="Back" onClick={() => (key === "default" ? navigate("/tabs") : navigate(-1))} />
      <Cover title={title} image={track?.image_url} size={64} />
      <div className="song-name">
        <Title>{title}</Title>
        <p className="pk-dim">
          <span>{track?.artist}</span> {tuning && <Tag>{tuningName(tuning)}</Tag>}
          {source === "ml" && <Tag>Auto-transcribed</Tag>}
        </p>
      </div>
      {children && <div className="song-actions">{children}</div>}
    </div>
  );
}

/** Asks for the same song once more. Only with an account; guests get the sign-in dialog. */
function useMakeAgain(job: TabJob | undefined) {
  const navigate = useNavigate();
  const { user } = useAuth();
  const prompt = useSignInPrompt();
  const toast = useToast();
  const [starting, setStarting] = useState(false);

  const again = async () => {
    if (!job?.track?.spotify_id || starting) return;
    if (!user) return prompt.open("generate");
    setStarting(true);
    try {
      const fresh = await generateTabs(job.track.spotify_id, true);
      navigate(`/tab/${fresh.job_id}`, { replace: true });
    } catch (err) {
      // 401 opens the sign-in dialog by itself.
      const status = errorStatus(err);
      if (status === 429) toast("Too many songs at once. Wait a while and try again.", { tone: "error" });
      else if (status !== 401) toast("Couldn't start that tab. Try again in a moment.", { tone: "error" });
    } finally {
      setStarting(false);
    }
  };
  return { again: () => void again(), starting };
}
