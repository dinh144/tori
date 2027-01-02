import { Component, lazy, Suspense } from "react";
import type { ComponentType, ReactNode } from "react";
import { Link } from "react-router";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { PageLoading } from "./states";

/** A page whose code loads when it is opened, not with the shop. */
export const lazyPage = <Props,>(load: () => Promise<ComponentType<Props>>) => lazy(async () => ({ default: await load() }));

/** An extra on a page: its code loads where it is shown, and without it the page stays as it is. */
export function extraPart<Props extends object>(load: () => Promise<ComponentType<Props>>) {
  const Part = lazyPage(() => load().catch((): ComponentType<Props> => () => null)) as ComponentType<Props>;
  return (props: Props) => <Suspense fallback={null}><Part {...props} /></Suspense>;
}

export const ReloadButton = ({ locale }: { locale: Locale }) => <Button onClick={() => window.location.reload()}>{locale === "vi" ? "Tải lại trang" : "Reload the page"}</Button>;

/** The ways on when something did not load. */
export const ReloadOrHome = ({ locale }: { locale: Locale }) => <p className="toolbar">
  <ReloadButton locale={locale} />
  <Link className="link" to="/">{locale === "vi" ? "Về trang chủ" : "Go to the home page"}</Link>
</p>;

/** Stands in place of a page that could not load. */
export function PageFailed({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  return <div role="alert">
    <h1>{vi ? "Không tải được trang này." : "This page could not load."}</h1>
    <p>{vi ? "Có thể cửa hàng vừa được cập nhật hoặc mạng bị ngắt. Hãy tải lại trang." : "The shop may have just been updated, or the connection dropped. Reload the page."}</p>
    <ReloadOrHome locale={locale} />
  </div>;
}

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
    if (this.state.failed !== undefined) return <PageFailed locale={this.props.locale} />;
    return <Suspense fallback={<PageLoading locale={this.props.locale} />}>{this.props.children}</Suspense>;
  }
}

/** Around a part of a page that loads when it is needed: if its file is gone, only `message` stands in its place and what was typed beside it stays. */
export class PartBoundary extends Component<{ message: ReactNode; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    return this.state.failed ? <p role="alert">{this.props.message}</p> : this.props.children;
  }
}
