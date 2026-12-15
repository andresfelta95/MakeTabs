import LibraryView from "../components/LibraryView";
import { SPRITES } from "../lib/sprites";
import { useAuth } from "../hooks/useAuth";
import { useTabHistory } from "../hooks/useSpotify";

export default function TabsLibrary() {
  const { user } = useAuth();
  const { data, isLoading } = useTabHistory(!!user);
  return (
    <LibraryView kind="tab" emptySprite={SPRITES.pick} accent="accent" jobs={data} isLoading={isLoading} />
  );
}
