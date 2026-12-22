import { useRef } from "react";
import { Button, ProgressScene } from "pixelkit";
import { isChordStep, jobSteps } from "../lib/steps";
import type { TabJob } from "../types";

interface TabProgressProps {
  job: TabJob;
  /** Your finished tabs are listed on /tabs. */
  signedIn: boolean;
  retrying: boolean;
  onRetry: () => void;
}

/** A tab being made, or one that failed. */
export default function TabProgress({ job, signedIn, retrying, onRetry }: TabProgressProps) {
  const chords = useRef(false);
  if (isChordStep(job.current_step)) chords.current = true;
  const { steps, current } = jobSteps(job.current_step, chords.current);
  const failed = job.status === "failed";
  return (
    <div className="stage-page">
      <ProgressScene
        title={failed ? "The band had to stop" : "Setting up the stage"}
        steps={steps}
        current={current}
        error={failed ? "This tab could not be made." : null}
      >
        {failed ? (
          <>
            {job.error && <p className="pk-mono pk-dim small job-error">{job.error}</p>}
            <div className="row">
              <Button kind="primary" icon="restore" busy={retrying} onClick={onRetry}>
                Try again
              </Button>
            </div>
          </>
        ) : (
          <p className="pk-dim">
            The tab opens here as soon as it is ready.
            {signedIn && " You can leave this page; you will find it in My tabs."}
          </p>
        )}
      </ProgressScene>
    </div>
  );
}
