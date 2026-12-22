import client from "./client";
import type { Folder, FolderDetail, FolderItem, FolderMembershipMap } from "../types";

export const getFolders = async (): Promise<Folder[]> => {
  const { data } = await client.get<Folder[]>("/folders");
  return data;
};

export const createFolder = async (name: string): Promise<Folder> => {
  const { data } = await client.post<Folder>("/folders", { name });
  return data;
};

export const renameFolder = async (folderId: string, name: string): Promise<Folder> => {
  const { data } = await client.patch<Folder>(`/folders/${folderId}`, { name });
  return data;
};

export const deleteFolder = async (folderId: string): Promise<void> => {
  await client.delete(`/folders/${folderId}`);
};

export const getFolder = async (folderId: string): Promise<FolderDetail> => {
  const { data } = await client.get<FolderDetail>(`/folders/${folderId}`);
  return data;
};

export const addToFolder = async (folderId: string, spotifyTrackId: string): Promise<FolderItem> => {
  const { data } = await client.post<FolderItem>(`/folders/${folderId}/items`, {
    spotify_track_id: spotifyTrackId,
  });
  return data;
};

export const removeFromFolder = async (folderId: string, spotifyTrackId: string): Promise<void> => {
  await client.delete(`/folders/${folderId}/items`, {
    params: { spotify_track_id: spotifyTrackId },
  });
};

export const getMemberships = async (): Promise<FolderMembershipMap> => {
  const { data } = await client.get<FolderMembershipMap>("/folders/memberships");
  return data;
};
