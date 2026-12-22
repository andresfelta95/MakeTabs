import { useRef, useState, type ReactNode } from "react";
import {
  EmptyState, GuitaristScene, Heading, Icon, LinkButton, Button, Panel, SearchField, Title, type IconName, type SceneHandle,
} from "pixelkit";
import Layout, { Loading } from "../components/Layout";
import PlaylistList from "../components/PlaylistList";
import TabRow from "../components/TabRow";
import TrackRow from "../components/TrackRow";
import { useSignInPrompt } from "../components/SignInPrompt";
import { providerLinkUrl } from "../api/auth";
import { useAuth } from "../hooks/useAuth";
import { useCatalog } from "../hooks/useCatalog";
import { useSignedInHome } from "../hooks/useSignedInHome";
import { loginHref, rememberSpotifyReturn } from "../lib/safeNext";
import { useDebounced } from "../lib/useDebounced";
import type { Track } from "../types";

/** `/`: search is the one thing to do here; the rest is what is ready to play. */
export default function Landing() {
  const { user, isLoading } = useAuth();
  const scene = useRef<SceneHandle>(null);
  const [text, setText] = useState("");
  const query = useDebounced(text.trim(), 400);
  const isSearching = query.length > 1;
  const guest = !isLoading && !user;
  const label = guest ? "Search the tab library" : "Search a song or an artist";

  // Typing plucks the strings: the search is the instrument.
  const type = (value: string) => {
    setText(value);
    if (value.length < text.length) return;
    const key = value.charCodeAt(value.length - 1) || 0;
    scene.current?.send({ type: "note", actor: "guitar", len: 0.2, vel: 0.8, string: (value.length % 6) + 1, fret: 1 + (key % 11) });
  };

  return (
    <Layout>
      <div className="stage-box">
        {/* Lower while you search, so the results are on the screen. */}
        <GuitaristScene ref={scene} size={isSearching ? "strip" : "full"} />
      </div>
      <div className="hero" data-searching={isSearching || undefined}>
        <Title>Any song, as guitar tabs</Title>
        <SearchField
          size="lg"
          label={label}
          placeholder={label}
          value={text}
          onChange={(e) => type(e.target.value)}
          onClear={() => setText("")}
        />
        {!isSearching && !isLoading && (
          <p className="pk-dim">
            {guest
              ? "Play every tab in the library. No account needed."
              : "Pick a song and MakeTabs writes its guitar tab from the recording."}
          </p>
        )}
      </div>
      {isLoading ? null : user ? (
        <SignedInHome query={query} isSearching={isSearching} hasSpotify={user.has_spotify} />
      ) : (
        <GuestHome query={query} isSearching={isSearching} />
      )}
    </Layout>
  );
}

// ── Guests: the library, and a way to ask for more ─────────────────────────

function GuestHome({ query, isSearching }: { query: string; isSearching: boolean }) {
  const { data, isLoading, isError } = useCatalog(isSearching ? query : "", 8);
  const prompt = useSignInPrompt();
  const items = data?.items ?? [];
  const more = (data?.total ?? 0) - items.length;

  return (
    <>
      <Block>
        <Heading level={2} count={data?.total}>
          {isSearching ? "In the library" : "Ready to play"}
        </Heading>
        {isLoading ? (
          <Loading label={isSearching ? "Searching" : "Loading the library"} />
        ) : isError ? (
          <p role="alert">Couldn't search the library. Try again in a moment.</p>
        ) : items.length === 0 ? (
          <EmptyState
            art={<Icon name="search" scale={2} />}
            title={isSearching ? "Not in the library yet" : "The library is empty"}
          >
            {isSearching ? `Nobody has made a tab for “${query}” yet.` : "Sign in and ask for the first song."}
          </EmptyState>
        ) : (
          <div className="two-lists">
            {items.map((job) => (
              <TabRow key={job.job_id} job={job} />
            ))}
          </div>
        )}
        {more > 0 && (
          <div className="more">
            <LinkButton href="/tabs" iconEnd="arrow-right">{`${more} more in the library`}</LinkButton>
          </div>
        )}
      </Block>
      {!isSearching && <HowItWorks />}
      <Offer
        title={isSearching && items.length === 0 ? `Want “${query}”?` : "Song not in the library?"}
        text="Sign in and ask for any song on Spotify. Use your email, Google or Spotify. There is no password."
      >
        {isSearching ? (
          <Button icon="user" onClick={() => prompt.open("generate")}>
            Sign in to ask
          </Button>
        ) : (
          <LinkButton icon="user" href={loginHref("/")}>
            Sign in to ask
          </LinkButton>
        )}
      </Offer>
    </>
  );
}

// ── Signed in: any song on Spotify, your playlists, your tabs ──────────────

interface SignedInHomeProps {
  query: string;
  isSearching: boolean;
  hasSpotify: boolean;
}

function SignedInHome({ query, isSearching, hasSpotify }: SignedInHomeProps) {
  const home = useSignedInHome({ query, isSearching, hasSpotify });

  const songs = (list: Track[]) => (
    <div className="two-lists">
      {list.map((track) => (
        <TrackRow
          key={track.spotify_id}
          track={track}
          onTab={(id) => void home.makeTab(id)}
          busy={home.loadingTrackId === track.spotify_id}
          tab={home.tabStatuses?.[track.spotify_id]}
        />
      ))}
    </div>
  );
  const error = home.error && (
    <p role="alert" className="error-text">
      {home.error}
    </p>
  );

  if (isSearching) {
    return (
      <Block>
        {error}
        <Heading level={2} count={home.searchLoading ? undefined : home.results.length}>
          Songs
        </Heading>
        {home.searchLoading ? (
          <Loading label="Searching" />
        ) : home.results.length === 0 ? (
          <EmptyState art={<Icon name="search" scale={2} />} title="No songs found">
            Check the spelling, or try the name of the artist.
          </EmptyState>
        ) : (
          songs(home.results)
        )}
      </Block>
    );
  }

  return (
    <>
      {error}
      <Block>
        <Heading
          level={2}
          count={home.myTabCount}
          hint="Every tab you ask for is saved here. Sort your favourites into folders."
        >
          My tabs
        </Heading>
        {home.latest.length > 0 && (
          <div className="two-lists">
            {home.latest.map((job) => (
              <TabRow key={job.job_id} job={job} />
            ))}
          </div>
        )}
        <div className="more">
          <LinkButton href="/tabs" iconEnd="arrow-right">
            Open my tabs
          </LinkButton>
        </div>
      </Block>

      {hasSpotify ? (
        <Block>
          <Heading level={2} count={home.playlistsLoading ? undefined : home.playlists.length}>
            Your playlists
          </Heading>
          {home.playlistsLoading ? (
            <Loading label="Loading your playlists" />
          ) : home.playlists.length === 0 ? (
            <p className="pk-dim">No playlists on your Spotify account yet.</p>
          ) : (
            <PlaylistList playlists={home.playlists} selectedId={home.playlistId} onSelect={home.setPlaylistId} />
          )}
          {home.playlistId && (
            <div className="open-playlist">
              <Heading level={2} count={home.playlistTracksLoading ? undefined : home.playlistSongs.length}>
                {home.playlistName ?? "Playlist"}
              </Heading>
              {home.playlistTracksLoading ? (
                <Loading label="Loading the songs" />
              ) : home.playlistUnavailable ? (
                <p>
                  Spotify only shares the songs of playlists you made or edit with others, so this one can't be opened
                  here. Search for its songs above, or copy them into a playlist of your own in Spotify.
                </p>
              ) : home.playlistSongs.length === 0 ? (
                <p className="pk-dim">This playlist is empty.</p>
              ) : (
                songs(home.playlistSongs)
              )}
            </div>
          )}
        </Block>
      ) : (
        <Offer
          title="Bring your playlists"
          text="You can already search for any song. Connect Spotify to pick songs from your own playlists too."
        >
          <LinkButton href={providerLinkUrl("spotify", "/")} onClick={() => rememberSpotifyReturn("/", true)}>
            Connect Spotify
          </LinkButton>
        </Offer>
      )}
      <HowItWorks />
    </>
  );
}

// ── Shared ─────────────────────────────────────────────────────────────────

function Block({ children }: { children: ReactNode }) {
  return <section className="block">{children}</section>;
}

/** One line about something more, with one way to get it. */
function Offer({ title, text, children }: { title: string; text: string; children: ReactNode }) {
  return (
    <Panel className="offer">
      <div>
        <h2 className="pk-h3">{title}</h2>
        <p className="pk-dim">{text}</p>
      </div>
      {children}
    </Panel>
  );
}

const STEPS: { icon: IconName; title: string; text: string }[] = [
  { icon: "search", title: "Search", text: "Look up a song by title or artist." },
  { icon: "guitar", title: "Get the tab", text: "MakeTabs listens to the recording and writes down the guitar." },
  { icon: "play", title: "Play along", text: "Press Play and follow the tab on your guitar." },
];

function HowItWorks() {
  return (
    <Block>
      <Heading level={2}>How it works</Heading>
      <ol className="how">
        {STEPS.map((step) => (
          <li key={step.title}>
            <Icon name={step.icon} scale={2} />
            <div>
              <h3 className="pk-h3">{step.title}</h3>
              <p className="pk-dim">{step.text}</p>
            </div>
          </li>
        ))}
      </ol>
    </Block>
  );
}
