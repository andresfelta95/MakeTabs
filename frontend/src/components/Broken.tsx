import { Component, type ReactNode } from "react";
import { Button, EmptyState } from "pixelkit";

/**
 * When a page fails. After a new release an open page can't load its old files:
 * loading it again helps.
 */
export default class Broken extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError = () => ({ failed: true });

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <main role="alert">
        <EmptyState
          title="A string snapped"
          action={<Button kind="primary" onClick={() => window.location.reload()}>Reload the page</Button>}
        >
          This page stopped working. Loading it again usually helps.
        </EmptyState>
      </main>
    );
  }
}
