import logging
from typing import Dict, List, Tuple

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

log = logging.getLogger(__name__)


class TestCaseDeduplicationEngine:

    def __init__(self, openai_api_key: str = None, similarity_threshold: float = 0.85):
        self.openai_api_key = openai_api_key
        self.similarity_threshold = similarity_threshold
        log.info(
            f"Initialized TestCaseDeduplicationEngine with threshold: {similarity_threshold}"
        )

    def deduplicate_test_cases(
        self, test_cases: List[Dict]
    ) -> Tuple[List[Dict], List[Dict]]:
        log.info(f"Starting deduplication of {len(test_cases)} test cases")
        if not test_cases:
            return ([], [])
        unique_test_cases = []
        removed_duplicates = []
        seen_test_case_signatures = set()
        for i, tc1 in enumerate(test_cases):
            is_duplicate_tc = False
            duplicate_reasons = []
            for j, tc2 in enumerate(unique_test_cases):
                title_similarity = self._calculate_text_similarity(
                    tc1.get("test_case_title", ""), tc2.get("test_case_title", "")
                )
                desc_similarity = self._calculate_text_similarity(
                    tc1.get("test_case_description", ""),
                    tc2.get("test_case_description", ""),
                )
                steps_similarity = self._calculate_test_steps_similarity(tc1, tc2)
                expected_similarity = self._calculate_text_similarity(
                    tc1.get("expected_result", ""), tc2.get("expected_result", "")
                )
                overall_similarity = self._calculate_overall_test_case_similarity(
                    tc1, tc2
                )
                if title_similarity > 0.95:
                    duplicate_reasons.append(
                        f"Very high title similarity: {title_similarity:.3f}"
                    )
                elif title_similarity > 0.9:
                    duplicate_reasons.append(
                        f"High title similarity: {title_similarity:.3f}"
                    )
                if desc_similarity > 0.85:
                    duplicate_reasons.append(
                        f"Description similarity: {desc_similarity:.3f}"
                    )
                if steps_similarity > 0.8:
                    duplicate_reasons.append(
                        f"Steps similarity: {steps_similarity:.3f}"
                    )
                if expected_similarity > 0.9:
                    duplicate_reasons.append(
                        f"Very high expected result similarity: {expected_similarity:.3f}"
                    )
                elif expected_similarity > 0.85:
                    duplicate_reasons.append(
                        f"High expected result similarity: {expected_similarity:.3f}"
                    )
                if title_similarity > 0.9 and expected_similarity > 0.85:
                    duplicate_reasons.append(
                        "High title and expected result similarity combination"
                    )
                if overall_similarity > 0.8:
                    duplicate_reasons.append(
                        f"Overall similarity: {overall_similarity:.3f}"
                    )
                if len(duplicate_reasons) >= 2 or overall_similarity > 0.85:
                    is_duplicate_tc = True
                    is_false_positive = False
                    if self.openai_api_key:
                        is_false_positive = self._check_false_positive_ai(
                            tc1, tc2, overall_similarity
                        )
                    removed_duplicates.append(
                        {
                            "removed_test_case": tc1,
                            "kept_test_case": tc2,
                            "comparison": {
                                "cosine_similarity": overall_similarity,
                                "similarity_breakdown": {
                                    "title": title_similarity,
                                    "description": desc_similarity,
                                    "steps": steps_similarity,
                                    "expected_result": expected_similarity,
                                },
                                "is_false_positive": is_false_positive,
                                "duplicate_reasons": duplicate_reasons,
                            },
                        }
                    )
                    break
            if not is_duplicate_tc:
                signature = self._create_test_case_signature(tc1)
                if signature not in seen_test_case_signatures:
                    unique_test_cases.append(tc1)
                    seen_test_case_signatures.add(signature)
                else:
                    existing_tc = next(
                        (
                            tc
                            for tc in unique_test_cases
                            if self._create_test_case_signature(tc) == signature
                        )
                    )
                    removed_duplicates.append(
                        {
                            "removed_test_case": tc1,
                            "kept_test_case": existing_tc,
                            "comparison": {
                                "cosine_similarity": 1.0,
                                "similarity_breakdown": {"signature_match": 1.0},
                                "is_false_positive": False,
                                "duplicate_reasons": ["Exact signature match"],
                            },
                        }
                    )
        log.info(
            f"Deduplication completed: {len(unique_test_cases)} unique, {len(removed_duplicates)} removed"
        )
        return (unique_test_cases, removed_duplicates)

    def _calculate_text_similarity(self, text1: str, text2: str) -> float:
        try:
            text1_clean = str(text1).strip().lower()
            text2_clean = str(text2).strip().lower()
            if not text1_clean or not text2_clean:
                return 0.0
            if text1_clean == text2_clean:
                return 1.0
            vectorizer = TfidfVectorizer(
                lowercase=True,
                stop_words="english",
                ngram_range=(1, 2),
                max_features=1000,
            )
            tfidf_matrix = vectorizer.fit_transform([text1_clean, text2_clean])
            similarity = cosine_similarity(tfidf_matrix[0:1], tfidf_matrix[1:2])[0][0]
            return round(similarity, 4)
        except Exception as e:
            log.error(f"Error calculating text similarity: {e}")
            return 0.0

    def _calculate_test_steps_similarity(self, tc1: Dict, tc2: Dict) -> float:
        try:
            steps1 = tc1.get("test_steps", {})
            steps2 = tc2.get("test_steps", {})
            plain_eng1 = steps1.get("plain_english", [])
            plain_eng2 = steps2.get("plain_english", [])
            if isinstance(plain_eng1, list) and isinstance(plain_eng2, list):
                plain_eng1_text = " ".join(plain_eng1)
                plain_eng2_text = " ".join(plain_eng2)
                plain_eng_similarity = self._calculate_text_similarity(
                    plain_eng1_text, plain_eng2_text
                )
            else:
                plain_eng_similarity = self._calculate_text_similarity(
                    str(plain_eng1), str(plain_eng2)
                )
            bdd1 = steps1.get("bdd", [])
            bdd2 = steps2.get("bdd", [])
            if isinstance(bdd1, list) and isinstance(bdd2, list):
                bdd1_text = " ".join(bdd1)
                bdd2_text = " ".join(bdd2)
                bdd_similarity = self._calculate_text_similarity(bdd1_text, bdd2_text)
            else:
                bdd_similarity = self._calculate_text_similarity(str(bdd1), str(bdd2))
            overall_steps_similarity = (plain_eng_similarity + bdd_similarity) / 2
            return round(overall_steps_similarity, 4)
        except Exception as e:
            log.error(f"Error calculating test steps similarity: {e}")
            return 0.0

    def _calculate_overall_test_case_similarity(self, tc1: Dict, tc2: Dict) -> float:
        try:
            title_sim = self._calculate_text_similarity(
                tc1.get("test_case_title", ""), tc2.get("test_case_title", "")
            )
            desc_sim = self._calculate_text_similarity(
                tc1.get("test_case_description", ""),
                tc2.get("test_case_description", ""),
            )
            steps_sim = self._calculate_test_steps_similarity(tc1, tc2)
            expected_sim = self._calculate_text_similarity(
                tc1.get("expected_result", ""), tc2.get("expected_result", "")
            )
            if title_sim >= 0.95 and expected_sim >= 0.9:
                overall_similarity = (
                    title_sim * 0.45
                    + desc_sim * 0.15
                    + steps_sim * 0.25
                    + expected_sim * 0.15
                )
            elif steps_sim >= 0.95:
                overall_similarity = (
                    title_sim * 0.35
                    + desc_sim * 0.15
                    + steps_sim * 0.35
                    + expected_sim * 0.15
                )
            elif title_sim >= 0.9 and expected_sim >= 0.85:
                overall_similarity = (
                    title_sim * 0.4
                    + desc_sim * 0.2
                    + steps_sim * 0.25
                    + expected_sim * 0.15
                )
            else:
                overall_similarity = (
                    title_sim * 0.4
                    + desc_sim * 0.25
                    + steps_sim * 0.2
                    + expected_sim * 0.15
                )
            return round(overall_similarity, 4)
        except Exception as e:
            log.error(f"Error calculating overall test case similarity: {e}")
            return 0.0

    def _create_test_case_signature(self, tc: Dict) -> str:
        try:
            title = str(tc.get("test_case_title", "")).strip().lower()
            description = str(tc.get("test_case_description", "")).strip().lower()
            expected = str(tc.get("expected_result", "")).strip().lower()
            signature_text = f"{title}|{description}|{expected}"
            return signature_text
        except Exception as e:
            log.error(f"Error creating test case signature: {e}")
            return str(tc)

    def _check_false_positive_ai(self, tc1: Dict, tc2: Dict, similarity: float) -> bool:
        try:
            if not self.openai_api_key or similarity < 0.8:
                return False
            if similarity > 0.95:
                return False
            return False
        except Exception as e:
            log.error(f"Error in AI false positive check: {e}")
            return False
