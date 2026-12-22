import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  addToFolder,
  createFolder,
  deleteFolder,
  getFolder,
  getFolders,
  getMemberships,
  removeFromFolder,
  renameFolder,
} from "../api/folders";

/** Folders are account-only: pass `enabled={!!user}`. */
export function useFolders(enabled = true) {
  return useQuery({
    queryKey: ["folders"],
    queryFn: getFolders,
    enabled,
    staleTime: 30_000,
  });
}

export function useFolder(folderId: string | null) {
  return useQuery({
    queryKey: ["folder", folderId],
    queryFn: () => getFolder(folderId!),
    enabled: !!folderId,
  });
}

export function useMemberships(enabled = true) {
  return useQuery({
    queryKey: ["folder-memberships"],
    queryFn: getMemberships,
    enabled,
    staleTime: 30_000,
  });
}

function useInvalidateFolders() {
  const queryClient = useQueryClient();
  // Awaited by the mutations: they stay pending until the page shows the new state.
  return () =>
    Promise.all(
      ["folders", "folder", "folder-memberships"].map((key) => queryClient.invalidateQueries({ queryKey: [key] }))
    );
}

export function useCreateFolder() {
  const invalidate = useInvalidateFolders();
  return useMutation({
    mutationFn: (name: string) => createFolder(name),
    onSuccess: invalidate,
  });
}

export function useRenameFolder() {
  const invalidate = useInvalidateFolders();
  return useMutation({
    mutationFn: ({ folderId, name }: { folderId: string; name: string }) =>
      renameFolder(folderId, name),
    onSuccess: invalidate,
  });
}

export function useDeleteFolder() {
  const invalidate = useInvalidateFolders();
  return useMutation({
    mutationFn: (folderId: string) => deleteFolder(folderId),
    onSuccess: invalidate,
  });
}

export function useAddToFolder() {
  const invalidate = useInvalidateFolders();
  return useMutation({
    mutationFn: ({ folderId, spotifyTrackId }: { folderId: string; spotifyTrackId: string }) =>
      addToFolder(folderId, spotifyTrackId),
    onSuccess: invalidate,
  });
}

export function useRemoveFromFolder() {
  const invalidate = useInvalidateFolders();
  return useMutation({
    mutationFn: ({ folderId, spotifyTrackId }: { folderId: string; spotifyTrackId: string }) =>
      removeFromFolder(folderId, spotifyTrackId),
    onSuccess: invalidate,
  });
}
