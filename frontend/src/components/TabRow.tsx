import { Led, ListRow, Tag } from "pixelkit";
import { trackLength } from "../lib/format";
import { stepLabel } from "../lib/steps";
import type { LibraryCardJob } from "../types";
import Cover from "./Cover";
import SaveToFolderButton from "./SaveToFolderButton";

/** A tab in a list. One that is still being made opens too, and shows how far it is. */
export default function TabRow({ job, save }: { job: LibraryCardJob; save?: boolean }) {
  const { track, status } = job;
  const title = track?.title ?? "Unknown";
  const working = status === "pending" || status === "processing";
  return (
    <ListRow
      href={job.job_id ? `/tab/${job.job_id}` : undefined}
      art={<Cover title={title} image={track?.image_url} />}
      title={title}
      meta={working ? `${stepLabel(job.current_step)}…` : track?.artist}
      end={
        working ? (
          <Led state="busy" label="Being made" />
        ) : status === "failed" ? (
          <Tag tone="danger">Failed</Tag>
        ) : (
          trackLength(track?.duration_ms)
        )
      }
      actions={save && track ? <SaveToFolderButton track={track} /> : undefined}
    />
  );
}
