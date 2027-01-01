import { t } from "@lingui/core/macro";
import { Component, type ErrorInfo, type ReactNode } from "react";

import { CenteredCardLayout } from "../../components/layouts";
import { WokuPose } from "../../components/delight/WokuPose";

type Props = {
  children: ReactNode;
  resetKey: string;
  /** Whole-page use (no console nav around it): a second way out when reloading the same page fails again. */
  escapeHref?: string;
};

type State = {
  error: Error | null;
};

export class StaffPanelErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("Staff panel render failed", error, info);
  }

  componentDidUpdate(previous: Props) {
    if (previous.resetKey !== this.props.resetKey && this.state.error) {
      this.setState({ error: null });
    }
  }

  render() {
    if (!this.state.error) return this.props.children;

    // A page that cannot load without a connection is not broken, so it says offline and shows no picture.
    const offline = navigator.onLine === false;

    // Whole-page use keeps the brand logo and its own <main>; a staff tab or the kiosk boundary draws neither.
    return <CenteredCardLayout standalone={Boolean(this.props.escapeHref)} state={{ status: "ready" }}
      media={{ icon: "TriangleAlert", tone: offline ? "warn" : "danger" }} title={offline ? t`You are offline.` : t`This page couldn't load`}
      body={offline ? t`Reconnect, then reload this page.` : t`Something went wrong on our side. Reloading usually fixes it.`}
      primary={{ label: t`Reload page`, onClick: () => window.location.reload() }}
      escape={this.props.escapeHref ? { label: t`Go to the home page`, href: this.props.escapeHref } : undefined}
      // Woku only on the whole-page use; never inside a staff panel (WokuPose also skips kiosk and TV routes).
      mascot={this.props.escapeHref && !offline ? <WokuPose pose="something-broke" /> : undefined} />;
  }
}
