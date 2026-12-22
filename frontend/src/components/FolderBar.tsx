import { useState, type FormEvent } from "react";
import { Button, IconButton, Modal } from "pixelkit";
import { useCreateFolder, useDeleteFolder, useFolders, useRenameFolder } from "../hooks/useFolders";
import type { Folder } from "../types";
import FocusField from "./FocusField";

interface FolderBarProps {
  totalCount: number;
  selectedId: string | null;
  onSelect: (folderId: string | null) => void;
}

/** One key per folder, with its number of songs, and the ways to make, rename and delete one. */
export default function FolderBar({ totalCount, selectedId, onSelect }: FolderBarProps) {
  const { data: folders } = useFolders();
  const [dialog, setDialog] = useState<"new" | "rename" | "delete" | null>(null);
  const selected = folders?.find((f) => f.id === selectedId);
  const close = () => setDialog(null);

  return (
    <div className="folder-bar" role="group" aria-label="Folders">
      <Button size="sm" icon="library" aria-pressed={selectedId === null} onClick={() => onSelect(null)}>
        {totalCount > 0 ? `All ${totalCount}` : "All"}
      </Button>
      {folders?.map((folder) => (
        <Button
          key={folder.id}
          size="sm"
          icon="folder"
          aria-pressed={folder.id === selectedId}
          onClick={() => onSelect(folder.id)}
        >
          {folder.tab_count > 0 ? `${folder.name} ${folder.tab_count}` : folder.name}
        </Button>
      ))}
      <Button size="sm" kind="ghost" icon="plus" onClick={() => setDialog("new")}>
        New folder
      </Button>
      {selected && (
        <span className="folder-keys">
          <IconButton size="sm" icon="pencil" label={`Rename ${selected.name}`} onClick={() => setDialog("rename")} />
          <IconButton size="sm" icon="trash" label={`Delete ${selected.name}`} onClick={() => setDialog("delete")} />
        </span>
      )}

      {dialog === "new" && <NewFolder onClose={close} onCreated={onSelect} />}
      {dialog === "rename" && selected && <RenameFolder folder={selected} onClose={close} />}
      {dialog === "delete" && selected && (
        <DeleteFolder folder={selected} onClose={close} onDeleted={() => onSelect(null)} />
      )}
    </div>
  );
}

const TAKEN = "That didn't work. Is there already a folder with this name?";

function NewFolder({ onClose, onCreated }: { onClose: () => void; onCreated: (id: string) => void }) {
  const create = useCreateFolder();
  return (
    <NameDialog
      title="New folder"
      action="Create"
      start=""
      busy={create.isPending}
      error={create.isError ? TAKEN : undefined}
      onClose={onClose}
      onName={(name) =>
        create.mutate(name, {
          onSuccess: (folder) => {
            onCreated(folder.id);
            onClose();
          },
        })
      }
    />
  );
}

function RenameFolder({ folder, onClose }: { folder: Folder; onClose: () => void }) {
  const rename = useRenameFolder();
  return (
    <NameDialog
      title="Rename the folder"
      action="Rename"
      start={folder.name}
      busy={rename.isPending}
      error={rename.isError ? TAKEN : undefined}
      onClose={onClose}
      onName={(name) =>
        name === folder.name ? onClose() : rename.mutate({ folderId: folder.id, name }, { onSuccess: onClose })
      }
    />
  );
}

function DeleteFolder({ folder, onClose, onDeleted }: { folder: Folder; onClose: () => void; onDeleted: () => void }) {
  const remove = useDeleteFolder();
  return (
    <Modal
      open
      onClose={onClose}
      title="Delete this folder?"
      actions={
        <>
          <Button onClick={onClose}>Keep it</Button>
          <Button
            kind="danger"
            icon="trash"
            busy={remove.isPending}
            onClick={() =>
              remove.mutate(folder.id, {
                onSuccess: () => {
                  onDeleted();
                  onClose();
                },
              })
            }
          >
            Delete
          </Button>
        </>
      }
    >
      <p>
        “{folder.name}” goes away. The songs in it stay in your tabs.
      </p>
      {remove.isError && (
        <p role="alert" className="error-text">
          Couldn't delete it. Try again.
        </p>
      )}
    </Modal>
  );
}

interface NameDialogProps {
  title: string;
  action: string;
  start: string;
  busy: boolean;
  error?: string;
  onClose: () => void;
  onName: (name: string) => void;
}

function NameDialog({ title, action, start, busy, error, onClose, onName }: NameDialogProps) {
  const [name, setName] = useState(start);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (name.trim() && !busy) onName(name.trim());
  };
  return (
    <Modal
      open
      onClose={onClose}
      title={title}
      actions={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button kind="primary" type="submit" form="folder-name" busy={busy} disabled={!name.trim()}>
            {action}
          </Button>
        </>
      }
    >
      <form id="folder-name" onSubmit={submit}>
        <FocusField label="Name" value={name} maxLength={100} onChange={(e) => setName(e.target.value)} error={error} />
      </form>
    </Modal>
  );
}
