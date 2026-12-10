import {
  ArrowDown,
  ArrowRight,
  ArrowUpRight,
  MessagesSquare,
  LayoutTemplate,
  ListTodo,
  PanelsTopLeft,
} from "lucide-react";
import Link from "next/link";

import styles from "./home.module.css";

const researchTools = [
  {
    name: "Deep Agent Chat",
    href: "/deep-agent-chat",
    description: "시장 데이터와 기술 지표, 미국 기업 공시와 모델링 결과를 한 대화에서 분석하세요.",
    icon: MessagesSquare,
  },
  {
    name: "OpenUI Gallery",
    href: "/open-ui/gallery",
    description: "차트, 표, 입력 컨트롤을 조합한 OpenUI 예제를 둘러보세요.",
    icon: PanelsTopLeft,
  },
];

const remoteApps = [
  { name: "Template", href: "/remotes/template", icon: LayoutTemplate },
  { name: "Todo", href: "/remotes/todo", icon: ListTodo },
];

export default function HomePage() {
  return (
    <div className={styles.home} lang="ko">
      <div className={styles.content}>
        <section className={styles.hero} aria-labelledby="home-title">
          <div className={styles.heroCopy}>
            <h1 id="home-title" lang="en">Research<br />Workspace<span>.</span></h1>
            <p>시장 데이터와 기업 공시를 탐색하고,<br className={styles.desktopBreak} /> 발견한 근거를 하나의 캔버스에 모아보세요.</p>
            <div className={styles.heroActions}>
              <Link className={styles.primaryLink} href="/research-canvas">
                리서치 캔버스 열기
                <ArrowRight aria-hidden="true" />
              </Link>
              <a className={styles.secondaryLink} href="#research-tools">
                도구 둘러보기
                <ArrowDown aria-hidden="true" />
              </a>
            </div>
          </div>
        </section>

        <section className={styles.tools} aria-labelledby="research-tools">
          <h2 id="research-tools" tabIndex={-1}>분석 도구</h2>
          <ul className={styles.toolGrid}>
            {researchTools.map(({ name, href, description, icon: Icon }) => (
              <li key={href}>
                <Link className={styles.toolLink} href={href} aria-label={name}>
                  <span className={styles.toolIcon}><Icon aria-hidden="true" /></span>
                  <ArrowUpRight className={styles.toolArrow} aria-hidden="true" />
                  <h3>{name}</h3>
                  <p>{description}</p>
                </Link>
              </li>
            ))}
          </ul>
        </section>

        <section className={styles.remotes} aria-labelledby="home-remotes">
          <div>
            <h2 id="home-remotes" lang="en">Remote Apps</h2>
            <p>앱을 열려면 BFF와 Vite Remote가 실행 중이어야 합니다.</p>
          </div>
          <ul className={styles.remoteLinks}>
            {remoteApps.map(({ name, href, icon: Icon }) => (
              <li key={href}>
                <Link href={href} lang="en">
                  <Icon aria-hidden="true" />
                  {name}
                  <ArrowUpRight className={styles.remoteArrow} aria-hidden="true" />
                </Link>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  );
}
