import client from "./client";
import type { CatalogPage, ChiptuneJob, TabJob } from "../types";

export interface CatalogQuery {
  q?: string;
  limit?: number;
  offset?: number;
}

const params = ({ q, limit = 40, offset = 0 }: CatalogQuery) => ({
  ...(q ? { q } : {}),
  limit,
  offset,
});

export const getCatalogTabs = async (query: CatalogQuery = {}): Promise<CatalogPage<TabJob>> => {
  const { data } = await client.get<CatalogPage<TabJob>>("/catalog/tabs", { params: params(query) });
  return data;
};

export const getCatalogChiptunes = async (
  query: CatalogQuery = {}
): Promise<CatalogPage<ChiptuneJob>> => {
  const { data } = await client.get<CatalogPage<ChiptuneJob>>("/catalog/chiptunes", {
    params: params(query),
  });
  return data;
};
