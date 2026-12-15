import LibraryView from "../components/LibraryView";
import { SPRITES } from "../lib/sprites";
import { useAuth } from "../hooks/useAuth";
import { useChiptuneHistory } from "../hooks/useSpotify";

export default function ChiptuneLibrary() {
  const { user } = useAuth();
  const { data, isLoading } = useChiptuneHistory(!!user);
  return (
    <LibraryView kind="chiptune" emptySprite={SPRITES.cart} accent="chip" jobs={data} isLoading={isLoading} />
  );
}
