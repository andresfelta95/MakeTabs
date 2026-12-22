import { useState, type FormEvent } from "react";
import { Button, IconButton, Modal, TextField, Toggle } from "pixelkit";
import {
  useAddToFolder,
  useCreateFolder,
  useFolders,
  useMemberships,
  useRemoveFromFolder,
} from "../hooks/useFolders";
import { useAuth } from "../hooks/useAuth";
import type { Track } from "../types";
import { useSignInPrompt } from "./SignInPrompt";

/**
 * Puts a song in folders. Folders belong to an account, so for a guest the
 * same button opens the sign-in dialog.
 */
export default function SaveToFolderButton({ track }: { track: Track }) {
  const { user } = useAuth();
  const prompt = useSignInPrompt();
  return user ? (
    <AccountSaveButton track={track} />
  ) : (
    <IconButton icon="folder" label={`Save ${track.title} to a folder`} onClick={() => prompt.open("folders")} />
  );
}

function AccountSaveButton({ track }: { track: Track }) {
  const [open, setOpen] = useState(false);
  const { data: memberships } = useMemberships();
  const saved = memberships?.[track.spotify_id] ?? [];
  return (
    <>
      <IconButton
        icon="folder"
        label={saved.length ? `${track.title} is in a folder. Change` : `Save ${track.title} to a folder`}
        pressed={saved.length > 0}
        onClick={() => setOpen(true)}
      />
      <Modal
        open={open}
        onClose={() => setOpen(false)}
        title="Save to a folder"
        actions={
          <Button kind="primary" onClick={() => setOpen(false)}>
            Done
          </Button>
        }
      >
        <FolderChoice track={track} saved={saved} />
      </Modal>
    </>
  );
}

function FolderChoice({ track, saved }: { track: Track; saved: string[] }) {
  const { data: folders } = useFolders();
  const createFolder = useCreateFolder();
  const add = useAddToFolder();
  const remove = useRemoveFromFolder();
  const [name, setName] = useState("");
  const spotifyTrackId = track.spotify_id;
  // What you just switched shows at once, before the server has answered.
  const [asked, setAsked] = useState<Record<string, boolean>>({});
  const change = async (folderId: string, on: boolean) => {
    setAsked((a) => ({ ...a, [folderId]: on }));
    try {
      await (on ? add : remove).mutateAsync({ folderId, spotifyTrackId });
    } catch {
      // `failed` below says so, and the switch goes back.
    } finally {
      setAsked(({ [folderId]: _, ...rest }) => rest);
    }
  };
  const failed = add.isError || remove.isError;

  const create = async (e: FormEvent) => {
    e.preventDefault();
    if (!name.trim() || createFolder.isPending) return;
    try {
      const folder = await createFolder.mutateAsync(name.trim());
      setName("");
      add.mutate({ folderId: folder.id, spotifyTrackId });
    } catch {
      // The field says so and keeps the name, so it can be changed.
    }
  };

  return (
    <>
      <p className="pk-dim">{track.title}</p>
      {folders?.length ? (
        <div className="folder-choice">
          {folders.map((folder) => (
            <Toggle
              key={folder.id}
              label={folder.name}
              checked={asked[folder.id] ?? saved.includes(folder.id)}
              onChange={(e) => void change(folder.id, e.target.checked)}
            />
          ))}
        </div>
      ) : (
        <p>No folders yet. Make the first one:</p>
      )}
      {failed && (
        <p role="alert" className="error-text">
          Couldn't change that folder. Try again.
        </p>
      )}
      <form className="field-row" onSubmit={(e) => void create(e)}>
        <TextField
          label="New folder"
          value={name}
          maxLength={100}
          onChange={(e) => setName(e.target.value)}
          error={createFolder.isError ? "That didn't work. Is there already a folder with this name?" : undefined}
        />
        <Button type="submit" icon="plus" busy={createFolder.isPending} disabled={!name.trim()}>
          Create
        </Button>
      </form>
    </>
  );
}
