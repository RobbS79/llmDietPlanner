"""
Django REST Framework serializers for dietary goals and plans.
"""
from rest_framework import serializers
from django.contrib.auth.models import User
from .models import DietaryGoal, DietaryPlan, Recipe, MealInstance, HistoricNutritionPlan


class DietaryGoalSerializer(serializers.ModelSerializer):
    """Serializer for DietaryGoal model."""
    user = serializers.ReadOnlyField(source='user.username')
    counts = serializers.ReadOnlyField(source='pool_counts')
    is_pool = serializers.BooleanField(read_only=True)

    class Meta:
        model = DietaryGoal
        fields = [
            'id',
            'user',
            'status',
            'prompt',
            'country',
            'city',
            'currency',
            'language_code',
            'num_days',
            'breakfast',
            'lunch',
            'dinner',
            'small_meals_per_day',
            'snacks_per_day',
            'breakfasts',
            'lunches',
            'dinners',
            'small_meals',
            'snacks',
            'counts',
            'is_pool',
            'shop',
            'created_at',
            'updated_at',
            'completed_at',
        ]
        read_only_fields = [
            'id',
            'status',
            'created_at',
            'updated_at',
            'completed_at',
        ]


class MealIdeaSerializer(serializers.Serializer):
    """Serializer for meal idea JSON structure."""
    name = serializers.CharField()
    description = serializers.CharField(required=False, allow_blank=True)
    ingredients = serializers.ListField(child=serializers.CharField())
    preparation_time = serializers.IntegerField(required=False, allow_null=True)
    nutritional_info = serializers.DictField(required=False, allow_null=True)


class ShoppingListItemSerializer(serializers.Serializer):
    """Serializer for shopping list item JSON structure."""
    ingredient = serializers.CharField()
    quantity = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    unit = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    notes = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    # Price information
    price = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, allow_null=True)
    price_total = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, allow_null=True)
    currency = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    matched_product_name = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    # Price transparency (Phase 4)
    price_source = serializers.CharField(required=False, allow_null=True)
    source_detail = serializers.CharField(required=False, allow_null=True)
    estimated = serializers.BooleanField(required=False, default=False)
    valid_until = serializers.CharField(required=False, allow_null=True)
    cross_store = serializers.CharField(required=False, allow_null=True)
    original_price = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, allow_null=True)
    discount_percentage = serializers.IntegerField(required=False, allow_null=True)


class DietaryPlanSerializer(serializers.ModelSerializer):
    """Serializer for DietaryPlan model."""
    # JSONField fields are already Python objects (lists/dicts), return them directly
    days = serializers.SerializerMethodField()
    meals = serializers.SerializerMethodField()
    shortfall = serializers.SerializerMethodField()

    # LLM usage information
    llm_usage = serializers.SerializerMethodField()

    class Meta:
        model = DietaryPlan
        fields = [
            'id',
            'days',
            'meals',
            'shortfall',
            'currency',
            'llm_usage',
            'created_at',
            'updated_at',
        ]
        read_only_fields = [
            'id',
            'days',
            'meals',
            'shortfall',
            'currency',
            'llm_usage',
            'created_at',
            'updated_at',
        ]

    def get_days(self, obj):
        """Return days JSONField as-is (already a Python list)."""
        # Support backward compatibility: if meal_ideas exists, convert to days format
        if hasattr(obj, 'meal_ideas') and obj.meal_ideas and not hasattr(obj, 'days'):
            # Legacy format - convert meal_ideas to days structure
            return []
        return obj.days if hasattr(obj, 'days') and obj.days else []

    def get_meals(self, obj):
        """Pool plans: the flat meal list. Legacy plans: None."""
        return obj.meals

    def get_shortfall(self, obj):
        debug = obj.grounding_debug if isinstance(obj.grounding_debug, dict) else {}
        short = debug.get('shortfall')
        return short if isinstance(short, dict) else {}

    def get_llm_usage(self, obj):
        """Return LLM usage information including tokens and cost."""
        if obj.llm_input_tokens is None:
            return None
        
        return {
            'input_tokens': obj.llm_input_tokens,
            'output_tokens': obj.llm_output_tokens,
            'total_tokens': obj.llm_total_tokens,
            'cost_usd': str(obj.llm_cost_usd) if obj.llm_cost_usd else None,
            'model': obj.llm_model_used,
        }


class DietaryGoalDetailSerializer(serializers.ModelSerializer):
    """Detailed serializer with nested dietary plan."""

    def get_basket_recipe_ids(self, goal):
        """Search-collection ids of this plan's dishes, in plan order and once each,
        so the plan page can fill the shopping list (site journey audit 2026-11-30).
        One Recipe row per slot (meal_identifier is unique), so this is the current plan."""
        from diet_planner.models import CuratedRecipe
        slugs = list(Recipe.objects.filter(dietary_goal=goal).exclude(curated_recipe_slug='')
                     .order_by('meal_identifier').values_list('curated_recipe_slug', flat=True))
        by_slug = dict(CuratedRecipe.objects.filter(slug__in=set(slugs), status=CuratedRecipe.Status.PUBLISHED)
                       .values_list('slug', 'id'))
        return list(dict.fromkeys(by_slug[s] for s in slugs if s in by_slug))

    dietary_plan = DietaryPlanSerializer(read_only=True, allow_null=True, required=False)
    user = serializers.ReadOnlyField(source='user.username')
    counts = serializers.ReadOnlyField(source='pool_counts')
    is_pool = serializers.BooleanField(read_only=True)
    basket_recipe_ids = serializers.SerializerMethodField()

    class Meta:
        model = DietaryGoal
        fields = [
            'id',
            'user',
            'basket_recipe_ids',
            'prompt',
            'dietary_restrictions',
            'status',
            'country',
            'city',
            'currency',
            'language_code',
            'num_days',
            'breakfast',
            'lunch',
            'dinner',
            'small_meals_per_day',
            'snacks_per_day',
            'breakfasts',
            'lunches',
            'dinners',
            'small_meals',
            'snacks',
            'counts',
            'is_pool',
            'shop',
            'store_mode',
            'created_at',
            'updated_at',
            'completed_at',
            'dietary_plan',
        ]
        # prompt / dietary_restrictions are EncryptedTextField: stored encrypted
        # at rest, decrypted on read here so the owner can see what they asked
        # for. Read-only — the request is immutable once the goal is created.
        read_only_fields = [
            'id',
            'user',
            'prompt',
            'dietary_restrictions',
            'status',
            'country',
            'city',
            'currency',
            'language_code',
            'num_days',
            'breakfast',
            'lunch',
            'dinner',
            'small_meals_per_day',
            'snacks_per_day',
            'breakfasts',
            'lunches',
            'dinners',
            'small_meals',
            'snacks',
            'counts',
            'is_pool',
            'shop',
            'store_mode',
            'created_at',
            'updated_at',
            'completed_at',
            'dietary_plan',
        ]
    
    def to_representation(self, instance):
        """Custom representation to handle missing dietary_plan gracefully."""
        # Get the base representation
        representation = super().to_representation(instance)
        
        # Try to get dietary_plan - handle DoesNotExist exception
        try:
            # Access the related plan - this might raise DoesNotExist
            plan = instance.dietary_plan
            if plan:
                # Serialize the plan
                representation['dietary_plan'] = DietaryPlanSerializer(plan).data
            else:
                representation['dietary_plan'] = None
        except DietaryPlan.DoesNotExist:
            representation['dietary_plan'] = None
        except AttributeError:
            # dietary_plan attribute doesn't exist
            representation['dietary_plan'] = None
        except Exception as e:
            # Log any other errors but set to None
            import logging
            logger = logging.getLogger(__name__)
            logger.error(f"Error serializing dietary_plan for goal {instance.id}: {str(e)}", exc_info=True)
            representation['dietary_plan'] = None
        
        return representation


def build_price_range(ingredients, servings, currency):
    """Honest per-recipe from-to cost from the static book, as a JSON-ready
    dict (or None). Factored out of `RecipeSerializer.get_price_range` so
    callers that must re-derive it against a *filtered* ingredient list
    (e.g. RecipeDetailView's pre-prepared-ingredient coherence pass) reuse
    the exact same math instead of hand-rolling a second path."""
    from .services.recipe_pricing import price_recipe

    r = price_recipe(ingredients or [], servings, currency=currency)
    if r is None:
        return None
    return {
        'low': round(r.low, 2),
        'high': round(r.high, 2),
        'per_portion_low': round(r.per_portion_low, 2) if r.per_portion_low is not None else None,
        'per_portion_high': round(r.per_portion_high, 2) if r.per_portion_high is not None else None,
        'currency': r.currency,
        'confident': r.confident,
        'priced_count': r.priced_count,
        'total_count': r.total_count,
    }


def build_shopping_list(ingredients, servings, currency):
    """Per-line priced shopping list as a JSON-ready dict (or None). See
    `build_price_range` for why this is a standalone function rather than a
    serializer method."""
    from .services.recipe_pricing import price_recipe_lines

    r = price_recipe_lines(ingredients or [], servings, currency=currency)
    if r is None:
        return None
    return {
        'lines': [
            {
                'name': line.name,
                'canonical': line.canonical,
                'consumed_cost': round(line.consumed_cost, 2) if line.consumed_cost is not None else None,
                'priced': line.priced,
                'verified': line.verified,
            }
            for line in r.lines
        ],
        'total_low': round(r.low, 2),
        'total_high': round(r.high, 2),
        'per_portion_low': round(r.per_portion_low, 2) if r.per_portion_low is not None else None,
        'per_portion_high': round(r.per_portion_high, 2) if r.per_portion_high is not None else None,
        'priced_count': r.priced_count,
        'total_count': r.total_count,
        'verified_count': r.verified_count,
        'currency': r.currency,
        'confident': r.confident,
    }


def build_deals(ingredients):
    """Currently-active leaflet deals on `ingredients`. Standalone for the
    same reason as `build_price_range`/`build_shopping_list`."""
    from .services.recipe_deals import recipe_deals
    return recipe_deals(ingredients or [])


class PublicRecipeListSerializer(serializers.ModelSerializer):
    """/recepty card rows: only what the cards render. The full RecipeSerializer
    prices every row (price_range, shopping_list) and was 9-11 s per page.
    Pass `deal_index` in context so a page builds the deal index once; the
    page also shares one ingredient-name -> canonical cache."""
    image_url = serializers.SerializerMethodField()
    deals = serializers.SerializerMethodField()

    class Meta:
        model = Recipe
        fields = [
            'id',
            'name',
            'slug',
            'description',
            'food_category',
            'image_url',
            'deals',
            'preparation_time',
            'servings',
        ]
        read_only_fields = fields

    def get_image_url(self, obj):
        return RecipeSerializer.get_image_url(self, obj)

    def get_deals(self, obj):
        from .services.recipe_deals import recipe_deals
        return recipe_deals(
            obj.ingredients or [],
            index=self.context.get('deal_index'),
            slug_cache=self.context.setdefault('slug_cache', {}),
        )


class RecipeSerializer(serializers.ModelSerializer):
    """Serializer for Recipe model."""
    dietary_goal_id = serializers.IntegerField(source='dietary_goal.id', read_only=True)
    image_url = serializers.SerializerMethodField()
    price_range = serializers.SerializerMethodField()
    deals = serializers.SerializerMethodField()
    shopping_list = serializers.SerializerMethodField()
    ingredients = serializers.SerializerMethodField()

    class Meta:
        model = Recipe
        fields = [
            'id',
            'meal_identifier',
            'dietary_goal_id',
            'name',
            'slug',
            'description',
            'food_category',
            'image_url',
            'price_range',
            'deals',
            'shopping_list',
            'instructions',
            'ingredients',
            'preparation_time',
            'cooking_time',
            'servings',
            'nutritional_info',
            'source_name',
            'source_url',
            'source_author',
            'curated_recipe_slug',
            'created_at',
            'updated_at',
        ]
        read_only_fields = [
            'id',
            'price_range',
            'deals',
            'shopping_list',
            'created_at',
            'updated_at',
        ]

    def get_ingredients(self, obj):
        """Display-clean ingredient list. Catalog-constrained generation stores
        internal strings like `pappudia tofu (#2153)`; never surface the brand /
        store-product id on the page, SSR, or JSON-LD. See
        services.ingredient_display."""
        from .services.ingredient_display import display_ingredients
        return display_ingredients(obj.ingredients)

    def get_image_url(self, obj):
        from .food_categories import DEFAULT_CATEGORY, FOOD_CATEGORIES
        from .food_images import dish_image_url, has_dish_image
        # Per-dish image (generate_recipe_images) beats the category stock one.
        if has_dish_image(obj.slug):
            return dish_image_url(obj.slug)
        category = obj.food_category if obj.food_category in FOOD_CATEGORIES else DEFAULT_CATEGORY
        return f"/static/food-images/{category}.webp"

    def get_price_range(self, obj):
        """Honest per-recipe from-to cost from the static book. Null when the
        recipe has no priceable ingredients. See recipe_pricing.price_recipe."""
        currency = getattr(obj.dietary_goal, 'currency', None) or 'CZK'
        return build_price_range(obj.ingredients, obj.servings, currency)

    def get_deals(self, obj):
        """Currently-active leaflet deals on this recipe's ingredients.
        See services.recipe_deals — active-only, never fabricated."""
        return build_deals(obj.ingredients)

    def get_shopping_list(self, obj):
        """Per-line priced shopping list: one row per non-optional ingredient
        with its consumed cost (or null if unpriced) plus the same low-high
        total as `price_range`. Null when the recipe has no ingredients.
        Both verified (ČSÚ-anchored) and estimate prices are surfaced — a
        line's `verified` flag drives the "odhad" marker in the UI, never
        whether a price is shown at all. See recipe_pricing.price_recipe_lines."""
        currency = getattr(obj.dietary_goal, 'currency', None) or 'CZK'
        return build_shopping_list(obj.ingredients, obj.servings, currency)


class MealInstanceSerializer(serializers.ModelSerializer):
    """Serializer for MealInstance model."""
    recipe = RecipeSerializer(read_only=True)
    recipe_id = serializers.IntegerField(source='recipe.id', read_only=True, allow_null=True)
    dietary_goal_id = serializers.IntegerField(source='dietary_goal.id', read_only=True)
    
    class Meta:
        model = MealInstance
        fields = [
            'id',
            'meal_identifier',
            'dietary_goal_id',
            'recipe',
            'recipe_id',
            'meal_name',
            'day_number',
            'meal_type',
            'is_cooked',
            'cooked_at',
            'notes',
            'created_at',
            'updated_at',
        ]
        read_only_fields = [
            'id',
            'created_at',
            'updated_at',
        ]


class MealInstanceCreateUpdateSerializer(serializers.ModelSerializer):
    """Serializer for creating/updating MealInstance (marking as cooked)."""

    class Meta:
        model = MealInstance
        fields = [
            'is_cooked',
            'notes',
        ]


class HistoricNutritionPlanSerializer(serializers.ModelSerializer):
    class Meta:
        model = HistoricNutritionPlan
        fields = [
            'id',
            'name',
            'pdf_filename',
            'pdf_size_bytes',
            'processing_status',
            'processing_error',
            'structured_constraints',
            'created_at',
        ]
        read_only_fields = fields
