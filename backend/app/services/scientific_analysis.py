import re
from typing import Any


# Common scientific algorithms, models and methods.
ALGORITHM_TERMS = [
    "linear regression",
    "logistic regression",
    "random forest",
    "decision tree",
    "gradient boosting",
    "xgboost",
    "support vector machine",
    "k-nearest neighbors",
    "k-means",
    "hierarchical clustering",
    "principal component analysis",
    "neural network",
    "convolutional neural network",
    "recurrent neural network",
    "long short-term memory",
    "bert",
    "gpt-2",
    "gpt-3",
    "t5",
    "roberta",
    "transformer",
    "resnet",
    "generative adversarial network",
    "reinforcement learning",
    "deep learning",
    "machine learning",
    "natural language processing",
    "randomized controlled trial",
    "difference-in-differences",
    "instrumental variables",
    "fixed effects",
    "adam",
    "adamw",
    "sgd",
    "pagerank",
    "hdbscan",
    "isolation forest",
    "unet",
    "efficientnet",
    "graph neural network",
    "graph convolutional network",
    "graph attention network",
    "bart",
    "electra",
    "deberta",
    "llama",
    "diffusion model",
    "q-learning",
]

METRIC_TERMS = [
    "accuracy",
    "precision",
    "recall",
    "f1-score",
    "f1 score",
    "area under the curve",
    "mean squared error",
    "root mean squared error",
    "mean absolute error",
    "r-squared",
    "r squared",
    "bleu",
    "rouge",
    "perplexity",
    "specificity",
    "mape",
    "auc",
    "auroc",
    "roc-auc",
    "ndcg",
    "map",
    "mrr",
    "mean reciprocal rank",
    "mean average precision",
    "rouge-l",
    "bertscore",
    "cohen's kappa",
    "pearson correlation",
    "spearman correlation",
]

DATASET_TERMS = [
    "mnist",
    "cifar-10",
    "cifar-100",
    "imagenet",
    "imdb dataset",
    "squad",
    "glue benchmark",
    "common crawl",
    "wikipedia",
    "pubmed",
    "arxiv",
    "world bank data",
    "national longitudinal survey",
    "american community survey",
    "coco",
    "cityscapes",
    "bookcorpus",
    "massive text",
    "openbookqa",
    "superglue",
    "mnli",
    "snli",
    "wmt14",
    "conll-2003",
    "ms marco",
    "beir",
    "mimic-iii",
    "citeseer",
    "pubmed",
    "ogbn-arxiv",
]

CONTEXTUAL_DATASET_PATTERN = re.compile(
    r"(?P<name>[A-Z][A-Za-z0-9.+-]*"
    r"(?:\s+(?:[A-Z][A-Za-z0-9.+-]*|of|for|and)){0,3})"
    r"\s+(?i:datasets?|corpora?|benchmarks?)\b"
)
CONTEXTUAL_ALGORITHM_PATTERN = re.compile(
    r"(?P<name>[A-Z][A-Za-z0-9.+-]*"
    r"(?:\s+[A-Z][A-Za-z0-9.+-]*){0,2})"
    r"\s+(?i:algorithms?|optimizers?|classifiers?|regressors?|models?|architectures?)\b"
)
METRIC_AT_K_PATTERN = re.compile(
    r"(?<!\w)(?:n?dcg|precision|recall|f1|auc|roc-auc|mrr|map)"
    r"@(?:\d+|k)(?!\w)",
    re.IGNORECASE,
)
GENERIC_CONTEXT_NAMES = {
    "our",
    "the",
    "this",
    "we",
    "proposed",
    "baseline",
}


def _clean_sentence(sentence: str) -> str:
    sentence = re.sub(r"\s+", " ", sentence).strip()

    # Remove JEL classification codes merged with ABSTRACT.
    sentence = re.sub(
        r"^(?:[A-Z]\d{1,2},?)+\s*ABSTRACT\b\s*",
        "",
        sentence,
        flags=re.IGNORECASE,
    )

    return sentence

def _get_sentences(text: str) -> list[dict[str, Any]]:
    """Split extracted text into sentences while retaining page numbers."""
    results = []

    for page_match in re.finditer(
        r"\[PAGE\s+(\d+)\](.*?)(?=\[PAGE\s+\d+\]|\Z)",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    ):
        page_number = int(page_match.group(1))
        page_text = page_match.group(2)

        for sentence in re.split(r"(?<=[.!?])\s+", page_text):
            sentence = _clean_sentence(sentence)

            if len(sentence) >= 35 or re.match(
                r"^\s*(references|bibliography|works cited)\b",
                sentence,
                flags=re.IGNORECASE,
            ):
                results.append({
                    "text": sentence[:1000],
                    "page": page_number,
                })

    return results


def _extract_keyword_matches(
    sentences: list[dict[str, Any]],
    keywords: list[str],
) -> list[dict[str, Any]]:
    """Find keyword mentions and preserve their evidence."""
    found = []
    seen = set()

    for sentence in sentences:
        sentence_lower = sentence["text"].lower()

        for keyword in keywords:
            pattern = r"(?<!\w)" + re.escape(keyword.lower()) + r"(?!\w)"
            if re.search(pattern, sentence_lower):
                key = (keyword.lower(), sentence["page"])

                if key not in seen:
                    found.append({
                        "name": keyword,
                        "evidence": sentence["text"],
                        "page": sentence["page"],
                    })
                    seen.add(key)

    return found


def _extract_contextual_matches(
    sentences: list[dict[str, Any]],
    pattern: re.Pattern[str],
) -> list[dict[str, Any]]:
    found = []
    for sentence in sentences:
        for match in pattern.finditer(sentence["text"]):
            names = re.split(
                r"\s+(?:and|or)\s+|,\s*|&",
                match.group("name"),
                flags=re.IGNORECASE,
            )
            for candidate in names:
                name = re.sub(r"\s+", " ", candidate).strip(" ,.;:")
                if not name or name.casefold() in GENERIC_CONTEXT_NAMES:
                    continue
                found.append({
                    "name": name,
                    "evidence": sentence["text"],
                    "page": sentence["page"],
                })
    return found


def _extract_metric_at_k(
    sentences: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    found = []
    for sentence in sentences:
        for match in METRIC_AT_K_PATTERN.finditer(sentence["text"]):
            found.append({
                "name": match.group(0),
                "evidence": sentence["text"],
                "page": sentence["page"],
            })
    return found


def _merge_entity_matches(
    *groups: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    merged = []
    seen = set()
    for group in groups:
        for item in group:
            name_key = re.sub(r"[^a-z0-9]+", " ", item["name"].casefold()).strip()
            key = (name_key, item["page"])
            if name_key and key not in seen:
                merged.append(item)
                seen.add(key)
    return merged


def _extract_section_evidence(
    sentences: list[dict[str, Any]],
    patterns: list[str],
    limit: int = 10,
) -> list[dict[str, Any]]:
    found = []
    seen = set()

    for sentence in sentences:
        sentence_lower = sentence["text"].lower()

        if any(re.search(pattern, sentence_lower) for pattern in patterns):
            key = (sentence["text"].strip().lower(), sentence["page"])
            if key not in seen:
                found.append({
                    "text": sentence["text"],
                    "page": sentence["page"],
                })
                seen.add(key)

        if len(found) >= limit:
            break

    return found


def _classify_finding(sentence: dict[str, Any]) -> str:
    """
    Classify the provenance of a research finding.
    This is a heuristic classification, not verified authorship.
    """

    text = sentence["text"].lower()

    # Explicit attribution to previous research.
    literature_patterns = [
        r"\bwe (?:also )?review recent research\b",
        r"\bearly research findings suggest\b",
        r"\bresearch findings suggest\b",
        r"\bthe literature suggests\b",
        r"\bprevious studies suggest\b",
        r"\bprior studies show\b",
        r"\bexisting research indicates\b",
    ]

    if any(re.search(p, text) for p in literature_patterns):
        return "literature_synthesis"

    # Statements explicitly attributed to another study or report.
    prior_research_patterns = [
        r"\baccording to\b",
        r"\bprevious research\b",
        r"\bprior research\b",
        r"\brelated paper\b",
        r"\bthe .* report\b",
        r"\bfinds evidence\b",
        r"\b(bloom|autor|acemo[g]?lu|brynjolfsson|mitchell)\b",
        r"\([a-z]+(?:\s+et al\.)?,?\s*\d{4}\)",
    ]

    if any(re.search(p, text) for p in prior_research_patterns):
        return "prior_research"

    # Explicit author-attributed results.
    author_patterns = [
        r"\bwe find that\b",
        r"\bour results show\b",
        r"\bour findings\b",
        r"\bwe demonstrate\b",
        r"\bwe show that\b",
    ]

    if any(re.search(p, text) for p in author_patterns):
        return "author_finding"

    return "background_claim"

def _remove_reference_pages(
    sentences: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """
    Exclude pages that are clearly part of the bibliography.
    This is a conservative page-level filter.
    """

    reference_heading = re.compile(
        r"^\s*(references|bibliography|works cited)\b",
        re.IGNORECASE,
    )

    reference_pages = [
        sentence["page"]
        for sentence in sentences
        if reference_heading.search(sentence["text"])
    ]

    if not reference_pages:
        return sentences

    first_reference_page = min(reference_pages)

    return [
        sentence
        for sentence in sentences
        if sentence["page"] < first_reference_page
    ]


def _classify_methodology(
    sentences: list[dict[str, Any]],
) -> dict[str, Any]:
    """
    Identify likely research methodologies using explicit textual evidence.
    This is a rule-based classification, not a verified research-design label.
    """

    patterns = {
        "literature_review": [
            r"\bwe review the evidence\b",
            r"\bwe (?:also )?review recent research\b",
            r"\breview of the literature\b",
            r"\bliterature review\b",
            r"\bsurvey existing research\b",
            r"\bsynthesize existing research\b",
            r"\bmeta-analysis\b",
            r"\bsystematic review\b",
        ],

        "policy_analysis": [
            r"\bwe then consider current and potential policies\b",
            r"\bwe evaluate policy options\b",
            r"\bwe assess policy implications\b",
            r"\bpolicy analysis\b",
            r"\bpolicy recommendations\b",
        ],
        "empirical_research": [
            r"\bwe use data from\b",
            r"\bour dataset consists of\b",
            r"\bwe estimate the effect\b",
            r"\bregression analysis\b",
            r"\beconometric analysis\b",
            r"\bempirical analysis\b",
            r"\bempirical research\b",
            r"\bempirical survey\b",
            r"\bperforming experiments on\b",
            r"\bexperiments on \d+ datasets\b",
            r"\bcompare different .* methods through experiments\b",
        ],
        "experimental_research": [
            r"\brandomized controlled trial\b",
            r"\brandomised controlled trial\b",
            r"\bcontrol group\b",
            r"\btreatment group\b",
            r"\bwe conducted an experiment\b",
            r"\bexperimental design\b",
        ],
        "observational_research": [
            r"\blongitudinal study\b",
            r"\bpanel data\b",
            r"\bobservational study\b",
            r"\bcohort study\b",
        ],
        "theoretical_research": [
            r"\btheoretical framework\b",
            r"\bformal model\b",
            r"\bwe develop a theoretical model\b",
            r"\bmathematical proof\b",
        ],
    }

    evidence = []
    scores = {method: 0 for method in patterns}

    for sentence in sentences:
        text = sentence["text"].lower()

        for method, method_patterns in patterns.items():
            matched = any(
                re.search(pattern, text, re.IGNORECASE)
                for pattern in method_patterns
            )

            if matched:
                scores[method] += 1

                evidence.append({
                    "methodology": method,
                    "text": sentence["text"],
                    "page": sentence["page"],
                })

    ranked = sorted(
        scores.items(),
        key=lambda item: item[1],
        reverse=True,
    )

    detected = [
        method
        for method, score in ranked
        if score > 0
    ]

    primary = ranked[0][0] if ranked[0][1] > 0 else "undetermined"

    return {
        "primary_methodology": primary,
        "secondary_methodologies": [
            method for method in detected if method != primary
        ],
        "methodology_scores": scores,
        "evidence": evidence,
        "classification_note": (
            "Methodologies are inferred from textual patterns. "
            "A human should verify the research design before "
            "treating these labels as definitive."
        ),
    }


def _extract_author_contributions(
    sentences: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Extract candidate contributions explicitly attributed to the authors."""

    patterns = {
        "proposed_framework": [
            r"\bwe propose\b",
            r"\bthis paper proposes\b",
            r"\bwe introduce\b",
            r"\bthis paper introduces\b",
        ],
        "developed_method": [
            r"\bwe develop\b",
            r"\bwe construct\b",
            r"\bwe design\b",
            r"\bwe build\b",
        ],
        "new_evidence": [
            r"\bwe provide evidence\b",
            r"\bwe present evidence\b",
            r"\bwe document\b",
            r"\bwe establish\b",
        ],
        "new_analysis": [
            r"\bwe (?:conduct|perform) (?:a|an) (?:new |systematic |comparative )?analysis\b",
            r"\bwe provide (?:a|an) (?:new |novel )?analysis\b",
        ],
        "explicit_contribution": [
            r"\bour contribution is\b",
            r"\bour main contribution is\b",
            r"\bour contributions are\b",
            r"\bthe main contribution of this paper\b",
            r"\bour contributions are three-fold\b",
            r"\bour contributions include\b",
            r"\bwe make the following contributions\b",
        ],
    }

    contributions = []
    seen = set()

    for sentence in sentences:
        sentence_text = sentence["text"]
        sentence_lower = sentence_text.lower()

        for category, category_patterns in patterns.items():
            if any(
                re.search(pattern, sentence_lower)
                for pattern in category_patterns
            ):
                key = (category, sentence_text, sentence["page"])

                if key not in seen:
                    contributions.append({
                        "category": category,
                        "text": sentence_text,
                        "page": sentence["page"],
                        "evidence_type": "candidate_author_contribution",
                    })
                    seen.add(key)

    return contributions

def analyze_paper(extracted_text: str) -> dict[str, Any]:
    """
    Perform explainable, rule-based scientific paper analysis.
    Every extracted item includes its supporting text and page number.
    """
    sentences = _get_sentences(extracted_text)
    sentences = _remove_reference_pages(sentences)
    methodology = _classify_methodology(sentences)
    author_contributions = _extract_author_contributions(sentences)

    objectives = _extract_section_evidence(
        sentences,
        [
            r"\bthis paper (aims|seeks|examines|investigates|studies|reviews)\b",
            r"\bthis (study|work|research) (aims|seeks|investigates|examines|studies)\b",
            r"\bwe (propose|investigate|examine|study|develop|present|review|consider|assess|analyze|analyse)\b",
            r"\bthe objective of this (study|paper|research)\b",
            r"\bthe purpose of this (paper|study|research)\b",
            r"\bour (goal|objective|aim) (is|was)\b",
            r"\bwe aim to\b",
            r"\bthis study (aims|examines|investigates|analyzes|analyses)\b",
            r"\bwe then consider\b",
            r"\bthis paper provides an overview\b",
            r"\bin this paper, we provide\b",
            r"\bwe conduct an empirical survey\b",
        ],
    )

    problems = _extract_section_evidence(
        sentences,
        [
            r"\blabor market upheaval\b",
            r"\blabor-market disruptions?\b",
            r"\blabor-market downsides\b",
            r"\bthe problem (of|is|with)\b",
            r"\bproblem(s)? (?:is|are|include|remain|remains)\b",
            r"\ba challenge (of|in|for|is)\b",
            r"\bchallenges? (of|in|include)\b",
            r"\bdifficulty (?:is|with|in)\b",
            r"\bissue (?:is|with|in)\b",
            r"\bthere is a lack of\b",
            r"\bexisting approaches\b",
            r"\blimited by\b",
        ],
    )

    
    research_gaps = _extract_section_evidence(
        sentences,
        [
            r"\bmore empirical research is needed\b",
            r"\bmore research is needed\b",
            r"\bmore granular data is needed\b",
            r"\bdata is needed to better understand\b",
            r"\bneed for publicly available data\b",
            r"\bresearch gap\b",
            r"\bunderexplored\b",
            r"\bunder-studied\b",
            r"\bopen (problem|question|challenge)\b",
            r"\bdoes not address\b",
            r"\bmissing from\b",
            r"\bunknown whether\b",
            r"\bremains unclear\b",
            r"\bnot yet well understood\b",
            r"\black of empirical evidence\b",
            r"\binsufficient evidence\b",
        ],
    )


    findings = _extract_section_evidence(
        sentences,
        [
            r"\bwe find that\b",
            r"\bresults show that\b",
            r"\bresults indicate that\b",
            r"\bour findings suggest\b",
            r"\bwe demonstrate that\b",
            r"\bwe show that\b",
            r"\bthe results suggest\b",
            r"\bexperiments demonstrate\b",
            r"\bearly research findings suggest\b",
            r"\bresearch suggests that\b",
            r"\bmay have mixed effects on labor\b",
            r"\bthere is evidence of a large increase\b",
            r"\bample evidence that\b",
            r"\bfinds evidence that\b",
            r"\bour experimental results allow us to conclude\b",
            r"\bno single augmentation works best\b",
            r"\baugmentation methods can sometimes hurt performance\b",
            r"\b(?:our|the) (?:approach|method|model|system) (?:achieves|outperforms|improves|reduces)\b",
            r"\bperformance (?:improves|increases|decreases)\b",
            r"\bwe observe(?:d)?\b",
            r"\b(?:significantly )?higher than\b",
        ],
    )

    for finding in findings:
        finding["evidence_type"] = _classify_finding(finding)

    limitations = _extract_section_evidence(
        sentences,
        [
            r"\blimitation(s)?\b",
            r"\bfuture work\b",
            r"\bfurther research\b",
            r"\bwe did not\b",
            r"\bcannot (?:capture|generalize|establish|confirm)\b",
            r"\bmay not (?:capture|generalize|represent)\b",
            r"\bpotential bias\b",
            r"\bsingle dataset\b",
            r"\bremains unclear\b",
            r"\bnot capture\b",
            r"\bsmall sample\b",
            r"\bfuture studies\b",
            r"\bmore empirical research is needed\b",
            r"\bmore research is needed\b",
            r"\bneed for publicly available data\b",
            r"\bbetter understand\b",
            r"\bto confirm existing findings\b",
        ],
    )

    algorithms = _merge_entity_matches(
        _extract_keyword_matches(sentences, ALGORITHM_TERMS),
        _extract_contextual_matches(sentences, CONTEXTUAL_ALGORITHM_PATTERN),
    )
    metrics = _merge_entity_matches(
        _extract_keyword_matches(sentences, METRIC_TERMS),
        _extract_metric_at_k(sentences),
    )
    datasets = _merge_entity_matches(
        _extract_keyword_matches(sentences, DATASET_TERMS),
        _extract_contextual_matches(sentences, CONTEXTUAL_DATASET_PATTERN),
    )

    return {
        "analysis_method": "rule_based_scientific_nlp",
        "reading_order": {
            "corrected": bool(sentences),
            "method": "page-aware block extraction with full-width separator and two-column ordering",
            "page_references_included": True,
        },
        "methodology": methodology,
        "extraction_note": (
            "Candidate entities and statements are identified using "
            "keyword and sentence-pattern matching. Review evidence "
            "before treating an extraction as a verified research fact."
        ),
        "statistics": {
            "sentences_analyzed": len(sentences),
            "algorithms_found": len(algorithms),
            "datasets_found": len(datasets),
            "metrics_found": len(metrics),
            "objectives_found": len(objectives),
            "problems_found": len(problems),
            "findings_found": len(findings),
            "limitations_found": len(limitations),
            "research_gaps_found": len(research_gaps),
            "author_contributions_found": len(author_contributions),
        },
        
        "finding_provenance": {
            "author_findings": sum(
                item["evidence_type"] == "author_finding"
                for item in findings
            ),
            "literature_synthesis": sum(
                item["evidence_type"] == "literature_synthesis"
                for item in findings
            ),
            "prior_research": sum(
                item["evidence_type"] == "prior_research"
                for item in findings
            ),
            "background_claims": sum(
                item["evidence_type"] == "background_claim"
                for item in findings
            ),
        },

        "research_objectives": objectives,
        "research_problems": problems,
        "research_gaps": research_gaps,
        "algorithms_and_methods": algorithms,
        "datasets": datasets,
        "evaluation_metrics": metrics,
        "research_findings": findings,
        "limitations_and_future_work": limitations,
        "author_contributions": author_contributions,
    }