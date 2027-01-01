# archivolt

글을 모아 두고 **어느 말이 어느 구절에서 나왔는지** 알려 주는 서재입니다. Claude 같은 언어 모델이 사람의 질문에 답할 때 씁니다. 논문이나 안내서를 넣어 두면 모델이 낱말로 찾고, 근거 구절을 열어 보고, 답이 무엇에 기대는지 적어 둡니다. 명령(`kg find`, `kg read` 등)으로도, MCP 서버로도 같은 답을 줍니다.

프로그램은 찾아서 보여 주기만 합니다. 모델을 부르지 않고 인터넷도 쓰지 않습니다. 무엇이 중요하고 옳은지는 모델과 사람이 판단합니다. 시험 삼아 써 볼 지어낸 글 세 편 말고는 들어 있는 글이 없습니다.

아키볼트(archivolt)는 아치를 따라 두른 테두리 장식입니다. 말의 앞부분이 자료를 모아 둔 곳(archive)과 같아 이름으로 골랐습니다.

## 깔기

[uv](https://docs.astral.sh/uv/)가 있으면 한 줄입니다.

    uv tool install --python 3.12 git+https://github.com/azucatoku/archivolt@v0.1.1

PDF도 넣으려면 PyMuPDF가 더 필요합니다. 이것은 사용 허락이 다르므로(AGPL-3.0) 따로 고르게 했습니다.

    uv tool install --python 3.12 --with pymupdf git+https://github.com/azucatoku/archivolt@v0.1.1

## 써 보기

    kg new --example                 지어낸 글 세 편이 든 작은 서재를 ~/kg에 만듭니다
    kg find reading lamp             낱말이 든 구절과 요점
    kg read W08d23c675d40/points/0   요점 하나와 그 근거 구절
    kg                               모델이 먼저 읽는 안내

다른 폴더에 두려면 환경 변수 `KG_HOME`에 그 폴더를 적습니다.

## MCP로 쓰기

Claude Code라면:

    claude mcp add archivolt -- kg mcp

기능은 여섯입니다. `guide`(안내), `find`(찾기), `read`(읽기), `ask`(그래프에 묻기)는 읽기만 하고, `note`(쓴 기록)와 `report`(틀린 것 알리기)는 파일에 한 줄을 덧붙입니다.

## 내 서재 만들기

    kg new                                                 빈 서재
    kg add 논문.pdf --title "제목" --from https://...       글 하나와 나온 곳 (.txt, .md, .pdf)
    kg card                                                모델이 요점 카드를 쓰는 규칙
    kg card W...                                           글을 구절 번호와 함께
    kg card 카드.json                                      카드를 검사해 넣기
    kg make                                                서재로 만들기. 이때부터 새 글이 찾아집니다

- 카드는 쓰시는 모델에게 `kg card`가 보여 주는 규칙대로 쓰게 합니다. 프로그램은 따온 말이 그 구절에 있는지, 숫자(`57`, `1,440`처럼 숫자로만 쓴 것)가 그 구절이나 글의 다른 곳 같은 낱말 뒤에 있는지만 봅니다. 말로 쓴 수, 글자에 붙은 숫자, 빠뜨린 조건은 보지 못합니다. 카드가 없어도 글은 찾아집니다.
- 이미 있는 글의 새 판은 `kg add 새파일.pdf --version-of W...`로 넣습니다.
- 제목이나 나온 곳을 잘못 적었으면 같은 파일을 고친 말과 함께 한 번 더 `kg add` 하면 바로잡힙니다. 도중에 끊긴 일은 다음 `kg add`나 `kg make`가 마저 끝냅니다.
- 백업할 것은 `store/`와 `records/` 두 폴더, 그리고 고쳤다면 `okg.json`입니다. `sets/`는 `kg make`가 만들고 지우는 곳이니 거기에는 아무것도 두지 마세요.

## 그래프 (없어도 됩니다)

`kg ask`는 글끼리 어떻게 이어지는지 묻는 명령입니다. 판단 기록(`store/judged/`)이 있어야 하는데, 그 판단을 모델에게 시키는 프로그램은 이 꾸러미에 없습니다. 그래서 새 서재에는 그래프가 없고, 없으면 없다고 말하며, 나머지는 그대로 됩니다. 판단 기록을 넣은 뒤에는 `kg make`와 `kg ask`에 Java 21과 Apache Jena 6이 필요하고, 그것이 없으면 `kg make`는 아무것도 바꾸지 않습니다.

## 자료함

`kg box new 프로젝트폴더`는 프로젝트 안에 `자료함` 폴더를 만듭니다. 자료와 결정, 결정이 기댄 구절을 모아 두고, 자료가 바뀌면 무엇을 다시 봐야 하는지 알려 줍니다.

## 하지 않는 일

뜻이 아니라 낱말로 찾습니다. 무엇이 빠졌는지는 말하지 않습니다. 글에 적힌 말이 옳은지는 따지지 않고, 그 말이 거기 있다는 것만 보여 줍니다.

사용 허락은 MIT입니다([LICENSE](LICENSE)). 인용하실 때는 [CITATION.cff](CITATION.cff)를 보세요.
