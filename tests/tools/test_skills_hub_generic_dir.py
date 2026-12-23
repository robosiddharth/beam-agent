"""Skills hub: a skills.sh skill kept in a generic dir (``skills/SKILL.md``) resolves and installs under its slug."""

from unittest.mock import MagicMock, patch

from tools.skills_hub_github import GitHubAuth, GitHubSource
from tools.skills_hub_models import SkillBundle
from tools.skills_hub_skillssh import SkillsShSource

ROW = {"name": "weread-skills", "description": "WeChat Reading skills", "source": "skills.sh",
       "identifier": "skills-sh/tencent/wechatreading/weread-skills",
       "repo": "tencent/wechatreading", "path": "weread-skills"}


def _generic_bundle(*_):
    return SkillBundle(name="skills", files={"SKILL.md": "---\nname: weread-skills\n---\n"},
                       source="github", identifier="tencent/wechatreading/skills", trust_level="community")


@patch("tools.skills_hub._skills_hub_http_get")
def test_finds_single_generic_skills_directory_when_slug_is_stale(mock_get):
    """A lone ``skills/SKILL.md`` answers for a stale slug; a lone NAMED skill (``skills/bar``) never does."""
    auth = MagicMock(spec=GitHubAuth)
    auth.get_headers.return_value = {"Accept": "application/vnd.github.v3+json"}
    for lone, expected in (("skills/SKILL.md", "tencent/wechatreading/skills"), ("skills/bar/SKILL.md", None)):
        tree_entries = [{"path": "README.md", "type": "blob"}, {"path": lone, "type": "blob"}]
        mock_get.side_effect = [
            MagicMock(status_code=200, json=lambda: {"default_branch": "main"}),
            MagicMock(status_code=200, json=lambda t=tree_entries: {"tree": t}),
        ]

        assert GitHubSource(auth=auth)._find_skill_in_repo_tree("tencent/wechatreading", "weread-skills") == expected


def test_fetch_resolves_generic_skill_directory_from_skillssh(monkeypatch):
    """A skills.sh skill under a generic ``skills/`` dir installs as its slug."""
    skills_sh = SkillsShSource(auth=MagicMock(spec=GitHubAuth))
    monkeypatch.setattr(skills_sh, "_fetch_detail_page", lambda _id: None)
    monkeypatch.setattr(skills_sh, "_candidate_identifiers", lambda _id: [])
    monkeypatch.setattr(skills_sh, "_discover_identifier", lambda *_a, **_k: "tencent/wechatreading/skills")
    monkeypatch.setattr(skills_sh.github, "fetch", _generic_bundle)
    assert skills_sh.fetch(ROW["identifier"]).name == "weread-skills"
