import { Component, lazy, Suspense } from "react";
import type { ComponentType, ReactNode } from "react";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { PageLoading } from "./states";

/** A page whose code loads when it is opened, not with the shop. */
export const lazyPage = <Props,>(load: () => Promise<ComponentType<Props>>) => lazy(async () => ({ default: await load() }));

/** Shows a reload button when a page cannot load: a new release removes the old files, and only a reload finds the new ones. */
export class PageBoundary extends Component<{ locale: Locale; path: string; children: ReactNode }, { failed?: string }> {
  state: { failed?: string } = {};

  static getDerivedStateFromError() {
    return { failed: "" };
  }

  static getDerivedStateFromProps({ path }: { path: string }, { failed }: { failed?: string }) {
    if (failed === undefined || failed === path) return null;
    // The first render after the failure notes the path; another path tries again.
    return { failed: failed === "" ? path : undefined };
  }

  render() {
    const vi = this.props.locale === "vi";
    if (this.state.failed !== undefined) return <div role="alert">
      <h1>{vi ? "Không tải được trang này." : "This page could not load."}</h1>
      <p>{vi ? "Có thể cửa hàng vừa được cập nhật hoặc mạng bị ngắt. Hãy tải lại trang." : "The shop may have just been updated, or the connection dropped. Reload the page."}</p>
      <Button onClick={() => window.location.reload()}>{vi ? "Tải lại trang" : "Reload the page"}</Button>
    </div>;
    return <Suspense fallback={<PageLoading locale={this.props.locale} />}>{this.props.children}</Suspense>;
  }
}
